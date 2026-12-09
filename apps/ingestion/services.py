"""Writes for the syllabus wizard (T1.2): create a job on upload (S6-01)."""

from __future__ import annotations

import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.catalog.services import ensure_term_open
from apps.core import audit
from apps.core.jobs import enqueue_on_commit

from .files import DOCX, JPEG, PDF, PNG, WEBP
from .models import IngestionJob

# Each run costs about $0.20-0.35 (spec 7.7). The cap means a stuck "retry" habit or a bug in a
# loop can't spend the monthly budget in an afternoon; no real instructor needs more in a day.
DAILY_UPLOAD_LIMIT = 10
EXTENSIONS = {PDF: ".pdf", DOCX: ".docx", PNG: ".png", JPEG: ".jpg", WEBP: ".webp"}


def create_syllabus_job(user, offering, uploaded_file, *, media_type: str) -> IngestionJob:
    """Store the file under a random name, create a PENDING job, and queue the extraction
    once the job row is committed (never before: the worker would find no row)."""
    from .tasks import run_syllabus_extraction  # local import: tasks imports the app's other modules

    ensure_term_open(offering)
    since = timezone.now() - timedelta(days=1)
    recent = IngestionJob.objects.filter(created_by=user, kind=IngestionJob.Kind.SYLLABUS, created_at__gte=since).count()
    if recent >= DAILY_UPLOAD_LIMIT:
        raise ValidationError(
            f"You've uploaded {DAILY_UPLOAD_LIMIT} syllabi in the last 24 hours. "
            "Please try again tomorrow or set up the course manually."
        )

    original_name = uploaded_file.name[:255]
    uploaded_file.name = f"{uuid.uuid4().hex}{EXTENSIONS[media_type]}"  # random name on disk (spec 7.8)
    with transaction.atomic():
        job = IngestionJob.objects.create(
            offering=offering,
            kind=IngestionJob.Kind.SYLLABUS,
            file=uploaded_file,
            original_filename=original_name,
            created_by=user,
        )
        audit.record(user, "syllabus.upload", job, after={"file": original_name}, offering=offering)
        enqueue_on_commit(run_syllabus_extraction, job.pk)
    return job
