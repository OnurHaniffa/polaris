from django.core.exceptions import ValidationError
from django.db import transaction

from .models import ExportJob
from .tasks import build_export


def request_export(user, *, kind, fmt, offering=None, program=None, params=None) -> ExportJob:
    """Create an export job and queue it once the row is committed."""
    if fmt not in ExportJob.Format.values:
        raise ValidationError("Unknown export format.")
    if kind == ExportJob.Kind.COURSE and offering is None:
        raise ValidationError("A course export needs an offering.")
    if kind == ExportJob.Kind.DEPARTMENT and program is None:
        raise ValidationError("A department export needs a program.")
    with transaction.atomic():
        job = ExportJob.objects.create(
            kind=kind, fmt=fmt, offering=offering, program=program, params=params or {}, created_by=user
        )
        transaction.on_commit(lambda: build_export.delay(job.pk))
    return job
