"""Writes for the grading app: draft grades (S2-06), publish and unpublish (S3-01), bulk upload (S4-03)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.accounts.permissions import can_grade_offering, can_view_offering, is_assistant
from apps.catalog.models import Enrollment, Term
from apps.catalog.services import ensure_term_open
from apps.core import audit
from apps.ingestion.models import IngestionJob
from apps.outcomes.models import Assessment
from apps.scoring.tasks import schedule_refresh

from . import upload
from .models import Grade
from .selectors import publish_preview

EXCUSED_WORDS = frozenset({"EX", "EXC", "EXCUSED", "M", "MUAF"})
_NUMBER = re.compile(r"^\d{1,5}(?:[.,]\d{1,2})?$")
GRADE_AUDIT_FIELDS = ("score", "is_excused")
CENT = Decimal("0.01")


def _plain(value: Decimal) -> str:
    """100.00 -> '100', 85.50 -> '85.5'. For messages only."""
    return format(value.normalize(), "f")


def parse_score_input(raw: str | None, max_score: Decimal, *, label: str = "this assessment") -> tuple[Decimal | None, bool]:
    """Turn what an instructor typed into (score, is_excused).

    ""          -> (None, False)   no grade
    "EX", "m"   -> (None, True)    excused (P6)
    "85,5"      -> (Decimal("85.5"), False)
    Raises ValidationError with a message a person can act on.
    """
    text = (raw or "").strip()
    if not text:
        return None, False
    if text.upper() in EXCUSED_WORDS:
        return None, True
    if text.startswith("-"):
        raise ValidationError("Scores can't be negative.", code="negative")
    if not _NUMBER.match(text):
        raise ValidationError(
            "Enter a number like 85 or 85,5 (at most 2 decimals), or EX for excused.",
            code="invalid",
        )
    value = Decimal(text.replace(",", "."))
    if value > max_score:
        raise ValidationError(f"Max for {label} is {_plain(max_score)}", code="over_max")
    return value, False


def _lock_open_term(offering) -> None:
    """Lock the offering's term row and refuse if it is closed.
    Must be called inside transaction.atomic()."""
    term = Term.objects.select_for_update(no_key=True).get(pk=offering.term_id)
    offering.term = term  # ensure_term_open reads offering.term.status
    ensure_term_open(offering)


def save_grade(user, assessment, enrollment, raw: str | None) -> Grade | None:
    """Save one draft grade from the grade sheet (B6).

    Writes Grade.score / Grade.is_excused only. Never touches published_score: students
    and every score calculation keep seeing the published value until the next publish (D2).
    Returns the grade, or None when the cell was blank and no grade existed (nothing to do).
    """
    if enrollment.offering_id != assessment.offering_id:
        raise ValidationError("This student is not enrolled in this course.", code="wrong_offering")
    if enrollment.status != Enrollment.Status.ENROLLED:
        raise ValidationError("This student has dropped the course.", code="dropped")
    score, is_excused = parse_score_input(raw, assessment.max_score, label=assessment.name)
    offering = assessment.offering
    if not (can_view_offering(user, offering) or is_assistant(user, offering)):
        raise PermissionDenied

    with transaction.atomic():
        _lock_open_term(offering)
        if not can_grade_offering(user, offering):
            raise PermissionDenied
        grade = Grade.objects.select_for_update().filter(assessment=assessment, enrollment=enrollment).first()
        if grade is None:
            if score is None and not is_excused:
                return None  # blank cell, no grade: nothing to write
            grade = Grade(assessment=assessment, enrollment=enrollment)
            before = None
        else:
            if (grade.score, grade.is_excused) == (score, is_excused):
                return grade  # unchanged: no write, no audit noise
            before = audit.snapshot(grade, GRADE_AUDIT_FIELDS)

        # Same form as the column (decimal_places=2), so audit before/after read "75.00" alike.
        grade.score = None if score is None else score.quantize(CENT)
        grade.is_excused = is_excused
        grade.updated_by = user
        grade.save()
        audit.record(
            user,
            "grade.update",
            grade,
            before=before,
            after=audit.snapshot(grade, GRADE_AUDIT_FIELDS),
            offering=offering,
        )
    return grade


@dataclass(frozen=True)
class PublishResult:
    published: int  # students who now see a numeric score
    excused: int  # students who now see "excused"
    skipped_missing: int  # enrolled students with no grade: skipped, not zero (P5)
    changed: int  # grades whose visible value changed with this publish


def _iso(value):
    return value.isoformat() if value is not None else None


def publish_assessment(user, assessment, *, expected_changes: int | None = None) -> PublishResult:
    """Make the current draft grades of one assessment visible to students, all at once (B7)."""
    with transaction.atomic():
        schedule_refresh(assessment.offering_id)
        locked = Assessment.objects.select_for_update(of=("self",)).select_related("offering").get(pk=assessment.pk)
        offering = locked.offering
        _lock_open_term(offering)

        preview = publish_preview(locked)
        if preview.graded + preview.excused == 0:
            raise ValidationError(f"{locked.name} has no grades to publish yet.", code="empty")
        if preview.changes == 0:
            raise ValidationError(f"Nothing new to publish for {locked.name}.", code="no_changes")
        if expected_changes is not None and expected_changes != preview.changes:
            raise ValidationError(
                f"Grades for {locked.name} changed while the confirmation was open "
                f"({expected_changes} → {preview.changes} changes). Please review and publish again.",
                code="stale",
            )

        now = timezone.now()
        Grade.objects.filter(assessment=locked).update(
            published_score=F("score"),
            published_is_excused=F("is_excused"),
            published_at=now,
        )
        before = {"published_at": _iso(locked.published_at), "published_by": locked.published_by_id}
        locked.published_at = now
        locked.published_by = user
        locked.save(update_fields=["published_at", "published_by"])

        result = PublishResult(
            published=preview.graded,
            excused=preview.excused,
            skipped_missing=preview.missing,
            changed=preview.changes,
        )
        audit.record(
            user,
            "assessment.publish",
            locked,
            before=before,
            after={
                "published_at": now.isoformat(),
                "published_by": user.pk,
                "published": result.published,
                "excused": result.excused,
                "skipped_missing": result.skipped_missing,
                "changed": result.changed,
            },
            offering=offering,
        )
        # T2.3 adds: transaction.on_commit(lambda: refresh_scores.delay(offering.id))
    assessment.published_at = locked.published_at  # keep the caller's object in sync
    assessment.published_by = locked.published_by
    return result


def unpublish_assessment(user, assessment, *, reason: str) -> int:
    """Hide all published grades of one assessment again. Returns how many grades were hidden."""
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ValidationError("Say briefly why you are unpublishing (at least 5 characters).", code="reason")
    with transaction.atomic():
        schedule_refresh(assessment.offering_id)
        locked = Assessment.objects.select_for_update(of=("self",)).select_related("offering").get(pk=assessment.pk)
        offering = locked.offering
        _lock_open_term(offering)
        if locked.published_at is None:
            raise ValidationError(f"{locked.name} is not published.", code="not_published")

        hidden = (
            Grade.objects.filter(assessment=locked)
            .exclude(published_at=None)
            .update(published_score=None, published_is_excused=False, published_at=None)
        )
        before = {"published_at": _iso(locked.published_at), "published_by": locked.published_by_id}
        locked.published_at = None
        locked.published_by = None
        locked.save(update_fields=["published_at", "published_by"])
        audit.record(
            user,
            "assessment.unpublish",
            locked,
            before=before,
            after={"published_at": None, "hidden": hidden, "reason": reason},
            offering=offering,
        )
    assessment.published_at = None
    assessment.published_by = None
    return hidden


# ---------- bulk upload (S4-03) ----------


@dataclass(frozen=True)
class UploadResult:
    created: int
    updated: int
    unchanged: int
    skipped_cells: int
    skipped_rows: int


def start_grade_upload(user, offering, uploaded_file) -> IngestionJob:
    """Read the file, guess the column mapping, and store both on a new job. No grades touched."""
    ensure_term_open(offering)
    rows = upload.read_table(uploaded_file)  # raises ValidationError on bad files
    mapping = upload.guess_mapping(rows[0], list(offering.assessments.all()), sample_rows=rows[1:51])

    original_name = Path(uploaded_file.name).name[:255]
    uploaded_file.seek(0)
    uploaded_file.name = f"{uuid4().hex}{Path(original_name).suffix.lower()}"  # random name on disk (spec 7.8)
    job = IngestionJob.objects.create(
        offering=offering,
        kind=IngestionJob.Kind.GRADES,
        file=uploaded_file,
        original_filename=original_name,
        status=IngestionJob.Status.PENDING,
        created_by=user,
        result={"rows": rows, "mapping": mapping.to_dict()},
    )
    audit.record(user, "grade_upload.start", job, after={"file": original_name, "rows": len(rows) - 1}, offering=offering)
    return job


def set_upload_mapping(user, job, mapping: upload.ColumnMapping) -> upload.DryRunReport:
    """Store the instructor's confirmed mapping and the dry-run report it produces."""
    if job.status == IngestionJob.Status.APPLIED:
        raise ValidationError("This upload was already applied.")
    ensure_term_open(job.offering)
    report = upload.dry_run(job.result["rows"], mapping, job.offering)
    job.result = {**job.result, "mapping": mapping.to_dict(), "report": report.to_dict()}
    job.status = IngestionJob.Status.READY
    job.save(update_fields=["result", "status", "updated_at"])
    return report


@transaction.atomic
def apply_grade_upload(user, job, *, skip_invalid: bool = False) -> UploadResult:
    """Write every valid cell as a DRAFT grade, in one transaction. Never publishes (T1.1 AC 2).

    The job row is locked first, so two clicks on Confirm can't apply the same file twice:
    the second waits, then sees APPLIED and stops."""
    job = IngestionJob.objects.select_for_update().select_related("offering__course").get(pk=job.pk)
    if job.kind != IngestionJob.Kind.GRADES:
        raise ValueError(f"Job {job.pk} is not a grade upload")
    if job.status == IngestionJob.Status.APPLIED:
        raise ValidationError("This upload was already applied.")
    if job.status != IngestionJob.Status.READY:
        raise ValidationError("Check the column mapping before confirming.")
    offering = job.offering
    _lock_open_term(offering)

    # Re-plan against the database as it is *now*. Someone may have typed grades in the sheet
    # between the preview and this click; the fresh plan never overwrites their change blindly.
    mapping = upload.ColumnMapping.from_dict(job.result["mapping"])
    report = upload.dry_run(job.result["rows"], mapping, offering)
    if report.has_blocking_errors and not skip_invalid:
        raise ValidationError("The file still has errors. Fix them, or tick “Skip the problem cells and rows”.")

    to_write = [change for change in report.changes if change.kind != "unchanged"]
    existing = {
        (g.assessment_id, g.enrollment_id): g
        for g in Grade.objects.select_for_update(of=("self",)).filter(
            assessment__offering=offering,
            enrollment_id__in={c.enrollment_id for c in to_write},
        )
    }
    now = timezone.now()
    new_grades: list[Grade] = []
    changed: list[tuple[Grade, dict | None]] = []
    for change in to_write:
        score = None if change.new_score is None else change.new_score.quantize(CENT)  # same form as the sheet
        grade = existing.get((change.assessment_id, change.enrollment_id))
        if grade is None:
            grade = Grade(
                assessment_id=change.assessment_id,
                enrollment_id=change.enrollment_id,
                score=score,
                is_excused=change.new_excused,
                updated_by=user,
            )
            new_grades.append(grade)
            changed.append((grade, None))
        else:
            before = audit.snapshot(grade, GRADE_AUDIT_FIELDS)
            grade.score, grade.is_excused = score, change.new_excused
            grade.updated_by, grade.updated_at = user, now  # bulk_update skips auto_now: set it by hand
            changed.append((grade, before))

    Grade.objects.bulk_create(new_grades)  # PostgreSQL returns the new primary keys
    Grade.objects.bulk_update(
        [g for g, before in changed if before is not None], ["score", "is_excused", "updated_by", "updated_at"]
    )
    for grade, before in changed:
        # Same action as a change typed in the sheet; `via` tells the two apart in the history.
        audit.record(
            user,
            "grade.update",
            grade,
            before=before,
            after=audit.snapshot(grade, GRADE_AUDIT_FIELDS) | {"via": "upload", "job": job.pk},
            offering=offering,
        )

    result = UploadResult(
        created=sum(1 for _, before in changed if before is None),
        updated=sum(1 for _, before in changed if before is not None),
        unchanged=len(report.unchanged),
        skipped_cells=len(report.cell_errors),
        skipped_rows=sum(len(issue.rows) for issue in report.row_issues),
    )
    job.status = IngestionJob.Status.APPLIED
    job.applied_at = now
    job.result = {**job.result, "report": report.to_dict(), "applied": vars(result)}
    job.save(update_fields=["status", "applied_at", "result", "updated_at"])
    audit.record(user, "grade_upload.apply", job, after=vars(result), offering=offering)
    return result
