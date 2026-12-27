from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.catalog.models import Term
from apps.core import audit
from apps.core.models import AuditEvent
from apps.grading import services
from apps.grading.models import Grade
from apps.grading.tests.golden import GRADES_DIR
from apps.grading.upload import ColumnMapping
from apps.ingestion.models import IngestionJob

pytestmark = pytest.mark.django_db


def upload(course, filename, *, confirm_mapping=True):
    file = SimpleUploadedFile(filename, (GRADES_DIR / filename).read_bytes())
    job = services.start_grade_upload(course.instructor, course.offering, file)
    if confirm_mapping:
        services.set_upload_mapping(course.instructor, job, ColumnMapping.from_dict(job.result["mapping"]))
        job.refresh_from_db()
    return job


def test_start_stores_rows_and_a_random_file_name(upload_course):
    job = upload(upload_course, "clean.csv", confirm_mapping=False)
    assert job.kind == IngestionJob.Kind.GRADES
    assert job.status == IngestionJob.Status.PENDING
    assert job.original_filename == "clean.csv"
    assert "clean" not in job.file.name  # stored under a random name
    assert len(job.result["rows"]) == 7
    assert Grade.objects.count() == 0


def test_apply_clean_file_creates_drafts_only(upload_course):
    job = upload(upload_course, "clean.csv")
    result = services.apply_grade_upload(upload_course.instructor, job)
    assert (result.created, result.updated, result.unchanged) == (17, 0, 0)
    assert Grade.objects.count() == 17
    assert not Grade.objects.filter(published_score__isnull=False).exists()  # AC 2: nothing published
    assert Grade.objects.filter(is_excused=True).count() == 1
    elif_mid = Grade.objects.get(assessment=upload_course.midterm, enrollment=upload_course.enrollments["2026-0001"])
    assert elif_mid.score == Decimal("90") and elif_mid.updated_by == upload_course.instructor
    assert AuditEvent.objects.filter(action="grade.update", before__isnull=True).count() == 17  # same action as the sheet
    assert AuditEvent.objects.filter(action="grade_upload.apply").count() == 1
    job.refresh_from_db()
    assert job.status == IngestionJob.Status.APPLIED and job.applied_at is not None


def test_reuploading_the_same_file_changes_nothing(upload_course):
    services.apply_grade_upload(upload_course.instructor, upload(upload_course, "clean.csv"))
    events = AuditEvent.objects.count()
    result = services.apply_grade_upload(upload_course.instructor, upload(upload_course, "clean.csv"))
    assert (result.created, result.updated, result.unchanged) == (0, 0, 17)  # AC 3
    grade_events = AuditEvent.objects.filter(action__startswith="grade.").count()
    assert grade_events == 17  # no new grade events
    assert AuditEvent.objects.count() == events + 2  # start + apply only


def test_blocking_errors_stop_confirm_and_write_nothing(messy_existing):
    job = upload(messy_existing, "messy.csv")
    with pytest.raises(ValidationError, match="Skip the problem cells"):
        services.apply_grade_upload(messy_existing.instructor, job)
    assert Grade.objects.count() == 3


def test_skip_invalid_saves_the_rest(messy_existing):
    result = services.apply_grade_upload(messy_existing.instructor, upload(messy_existing, "messy.csv"), skip_invalid=True)
    assert (result.created, result.updated, result.unchanged) == (6, 1, 2)
    assert (result.skipped_cells, result.skipped_rows) == (3, 3)  # rows 6, 7 (duplicate) and 9 (not enrolled)
    elif_project = Grade.objects.get(assessment=messy_existing.project, enrollment=messy_existing.enrollments["2026-0001"])
    assert elif_project.score == Decimal("80")
    event = AuditEvent.objects.get(action="grade.update", entity_id=elif_project.pk)
    assert event.before == {"score": "75.00", "is_excused": False}
    assert event.after["score"] == "80.00" and event.after["via"] == "upload"  # stored like a sheet edit


def test_confirm_uses_the_database_as_it_is_now(messy_existing):
    job = upload(messy_existing, "messy.csv")
    Grade.objects.filter(assessment=messy_existing.project, enrollment=messy_existing.enrollments["2026-0001"]).update(
        score=Decimal("80")
    )
    result = services.apply_grade_upload(messy_existing.instructor, job, skip_invalid=True)
    assert result.updated == 0 and result.unchanged == 3


def test_confirm_reports_when_a_mapped_assessment_was_deleted(upload_course):
    job = upload(upload_course, "clean.csv")
    upload_course.midterm.delete()

    with pytest.raises(ValidationError, match="no longer exists"):
        services.apply_grade_upload(upload_course.instructor, job)

    assert Grade.objects.count() == 0
    job.refresh_from_db()
    assert job.status == IngestionJob.Status.READY


def test_cannot_apply_twice(upload_course):
    job = upload(upload_course, "clean.csv")
    services.apply_grade_upload(upload_course.instructor, job)
    with pytest.raises(ValidationError, match="already applied"):
        services.apply_grade_upload(upload_course.instructor, job)


def test_cannot_apply_before_mapping_is_confirmed(upload_course):
    job = upload(upload_course, "clean.csv", confirm_mapping=False)
    with pytest.raises(ValidationError, match="column mapping"):
        services.apply_grade_upload(upload_course.instructor, job)


def test_closed_term_blocks_upload(upload_course):
    job = upload(upload_course, "clean.csv")
    Term.objects.filter(pk=upload_course.offering.term_id).update(status=Term.Status.CLOSED)
    with pytest.raises(ValidationError):
        services.apply_grade_upload(upload_course.instructor, job)
    assert Grade.objects.count() == 0


def test_failure_midway_rolls_everything_back(upload_course, monkeypatch):
    job = upload(upload_course, "clean.csv")

    def explode(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(audit, "record", explode)  # the first audit write fails, after the grade writes
    with pytest.raises(RuntimeError):
        services.apply_grade_upload(upload_course.instructor, job)
    assert Grade.objects.count() == 0
    job.refresh_from_db()
    assert job.status == IngestionJob.Status.READY
