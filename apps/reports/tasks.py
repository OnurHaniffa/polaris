import logging
from datetime import timedelta

from celery import shared_task
from django.core.files.base import ContentFile
from django.utils import timezone

from .models import ExportJob

logger = logging.getLogger(__name__)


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
