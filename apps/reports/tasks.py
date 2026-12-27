import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core import signing
from django.core.files.base import ContentFile
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import Term

from .models import ExportJob, ReminderLog, ReminderPreference
from .reminders import build_reminders

logger = logging.getLogger(__name__)

UNSUBSCRIBE_SALT = "polaris.reminders.unsubscribe"


def unsubscribe_token(user) -> str:
    return signing.dumps(user.pk, salt=UNSUBSCRIBE_SALT)


@shared_task
def build_export(export_id: int) -> str:
    """Render one ExportJob. Idempotent: a DONE job is left alone (acks_late redelivery)."""
    from .exports import render_export

    job = ExportJob.objects.select_related("offering__course", "offering__term", "program").get(pk=export_id)
    if job.status == ExportJob.Status.DONE:
        return job.status
    job.status = ExportJob.Status.RUNNING
    job.save(update_fields=["status"])
    try:
        content, filename = render_export(job)
    except Exception as exc:  # any failure must end in FAILED, never a job stuck in RUNNING
        logger.exception("Export %s failed", job.pk)
        job.status = ExportJob.Status.FAILED
        job.error = f"{type(exc).__name__}: {exc}"[:2000]
        job.finished_at = timezone.now()
        job.save(update_fields=["status", "error", "finished_at"])
        return job.status
    job.file.save(filename, ContentFile(content), save=False)
    job.status = ExportJob.Status.DONE
    job.finished_at = timezone.now()
    job.save(update_fields=["file", "status", "finished_at"])
    return job.status


@shared_task
def purge_old_exports(days: int = 7) -> int:
    """Delete export files and rows older than `days`. Scheduled nightly by Celery beat."""
    cutoff = timezone.now() - timedelta(days=days)
    old = ExportJob.objects.filter(created_at__lt=cutoff)
    count = 0
    for job in old.iterator():
        if job.file:
            job.file.delete(save=False)
        count += 1
    old.delete()
    return count


def _send_reminder(instructor, term, items) -> None:
    site = settings.SITE_URL.rstrip("/")
    context = {
        "instructor": instructor,
        "term": term,
        "deadline": term.completion_deadline.due_on,
        "items": [
            {**item, "url": site + reverse("catalog:offering", kwargs={"offering_id": item["offering"]})} for item in items
        ],
        "unsubscribe_url": site + reverse("reports:reminders_unsubscribe", kwargs={"token": unsubscribe_token(instructor)}),
    }
    message = EmailMultiAlternatives(
        subject=f"POlaris: {len(items)} course(s) still incomplete for {term.name}",
        body=render_to_string("reports/email/reminder.txt", context),
        to=[instructor.email],
    )
    message.attach_alternative(render_to_string("reports/email/reminder.html", context), "text/html")
    message.send()


@shared_task
def send_completion_reminders() -> int:
    """Scheduled daily at 08:00 by Celery beat. Returns the number of emails sent."""
    today = timezone.localdate()
    opted_out = set(ReminderPreference.objects.filter(enabled=False).values_list("user_id", flat=True))
    sent = 0
    for term in Term.objects.filter(status=Term.Status.OPEN).select_related("completion_deadline"):
        for reminder in build_reminders(term, today):
            if reminder.instructor_id in opted_out:
                continue
            instructor = User.objects.get(pk=reminder.instructor_id)
            # Log first: a lost email is harmless (tomorrow's goes out), a duplicate is not.
            try:
                with transaction.atomic():
                    ReminderLog.objects.create(instructor=instructor, term=term, sent_on=today, items=reminder.items)
            except IntegrityError:
                continue  # already sent today
            try:
                _send_reminder(instructor, term, reminder.items)
            except Exception:  # one bad address must not stop everyone else's reminder
                logger.exception("Reminder to user %s failed", instructor.pk)
                continue
            sent += 1
    return sent
