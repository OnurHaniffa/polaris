"""Writes for the syllabus wizard (T1.2): create a job on upload (S6-01), apply or discard it (S6-03)."""

from __future__ import annotations

import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.catalog.models import CourseOffering
from apps.catalog.selectors import active_po_set
from apps.catalog.services import ensure_term_open
from apps.core import audit
from apps.core.jobs import enqueue_on_commit
from apps.grading.models import Grade
from apps.outcomes.models import Assessment, AssessmentLOWeight, LearningOutcome, LOPOWeight, Source
from apps.scoring.tasks import schedule_refresh

from .files import DOCX, JPEG, PDF, PNG, WEBP
from .models import IngestionJob
from .validation import Origin, ReviewDraft

# Each run costs about $0.20-0.35 (spec 7.7). The cap means a stuck "retry" habit or a bug in a
# loop can't spend the monthly budget in an afternoon; no real instructor needs more in a day.
DAILY_UPLOAD_LIMIT = 10
EXTENSIONS = {PDF: ".pdf", DOCX: ".docx", PNG: ".png", JPEG: ".jpg", WEBP: ".webp"}


def check_daily_limit(user) -> None:
    """File uploads and OBS imports share one limit: both end in the same paid model call."""
    since = timezone.now() - timedelta(days=1)
    recent = IngestionJob.objects.filter(created_by=user, kind=IngestionJob.Kind.SYLLABUS, created_at__gte=since).count()
    if recent >= DAILY_UPLOAD_LIMIT:
        raise ValidationError(
            f"You've uploaded {DAILY_UPLOAD_LIMIT} syllabi in the last 24 hours. "
            "Please try again tomorrow or set up the course manually."
        )


def create_obs_job(user, offering, url: str) -> IngestionJob:
    from .obs import validate_obs_url
    from .tasks import run_obs_import  # local import: tasks imports the app's other modules

    ensure_term_open(offering)
    clean = validate_obs_url(url)
    check_daily_limit(user)
    with transaction.atomic():
        job = IngestionJob.objects.create(
            offering=offering,
            kind=IngestionJob.Kind.SYLLABUS,
            source_url=clean,
            original_filename="obs-page.txt",
            created_by=user,
        )
        audit.record(user, "syllabus.upload", job, after={"obs_url": clean}, offering=offering)
        enqueue_on_commit(run_obs_import, job.pk)
    return job


def create_syllabus_job(user, offering, uploaded_file, *, media_type: str) -> IngestionJob:
    """Store the file under a random name, create a PENDING job, and queue the extraction
    once the job row is committed (never before: the worker would find no row)."""
    from .tasks import run_syllabus_extraction  # local import: tasks imports the app's other modules

    ensure_term_open(offering)
    check_daily_limit(user)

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


LOPO_SOURCE = {Origin.DOCUMENT: Source.SYLLABUS, Origin.AI_SUGGESTED: Source.AI_SUGGESTED, Origin.MANUAL: Source.MANUAL}


def offering_has_grades(offering) -> bool:
    return (
        Grade.objects.filter(assessment__offering=offering)
        .filter(Q(score__isnull=False) | Q(published_score__isnull=False) | Q(is_excused=True))
        .exists()
    )


def check_draft(draft: ReviewDraft, po_numbers: set[int]) -> list[str]:
    """Problems that would make Apply fail or write nonsense. Empty list = OK."""
    problems = []
    if not draft.los:
        problems.append("There are no learning outcomes.")
    if [lo.number for lo in draft.los] != list(range(1, len(draft.los) + 1)):
        problems.append("Learning outcome numbers must be 1, 2, 3… in order.")
    names = [a.name.strip() for a in draft.assessments]
    if any(not n for n in names):
        problems.append("Every assessment needs a name.")
    if len(names) != len(set(names)):
        problems.append("Two assessments have the same name.")
    for a in draft.assessments:
        if a.kind not in Assessment.Kind.values:
            problems.append(f"{a.name}: unknown kind “{a.kind}”.")
        if a.max_score <= 0:
            problems.append(f"{a.name}: max score must be positive.")
        if a.course_weight is not None and not (0 < a.course_weight <= 100):
            problems.append(f"{a.name}: course weight must be between 0 and 100.")
    lo_keys = {lo.key for lo in draft.los}
    a_keys = {a.key for a in draft.assessments}
    for c in draft.a_lo:
        if c.assessment_key not in a_keys or c.lo_key not in lo_keys:
            problems.append("A weight points at a removed row. Save the draft again.")
        elif not (0 < c.weight <= 100):
            problems.append("Assessment → LO weights must be between 0 and 100.")
    for c in draft.lo_po:
        if c.lo_key not in lo_keys:
            problems.append("A weight points at a removed learning outcome. Save the draft again.")
        elif c.po_number not in po_numbers:
            problems.append(f"PO {c.po_number} is not in the program's active outcome list.")
        elif not (1 <= c.weight <= 5):
            problems.append("LO → PO weights must be whole numbers from 1 to 5.")
    return list(dict.fromkeys(problems))  # de-duplicate, keep order


def setup_snapshot(offering) -> dict:
    """JSON-safe picture of an offering's whole setup, for the audit trail."""
    los = list(offering.learning_outcomes.order_by("number"))
    assessments = list(offering.assessments.all())
    return {
        "los": [{"number": lo.number, "description": lo.description, "source": lo.source} for lo in los],
        "assessments": [
            {
                "name": a.name,
                "kind": a.kind,
                "max_score": str(a.max_score),
                "course_weight": None if a.course_weight is None else str(a.course_weight),
            }
            for a in assessments
        ],
        "a_lo": [
            {"assessment": w.assessment.name, "lo": w.learning_outcome.number, "weight": str(w.weight)}
            for w in AssessmentLOWeight.objects.filter(assessment__offering=offering).select_related(
                "assessment", "learning_outcome"
            )
        ],
        "lo_po": [
            {"lo": w.learning_outcome.number, "po": w.program_outcome.number, "weight": w.weight, "source": w.source}
            for w in LOPOWeight.objects.filter(learning_outcome__offering=offering).select_related(
                "learning_outcome", "program_outcome"
            )
        ],
    }


def apply_syllabus_job(user, job: IngestionJob, *, replace: bool = False) -> CourseOffering:
    with transaction.atomic():
        schedule_refresh(job.offering_id)
        job = IngestionJob.objects.select_for_update().get(pk=job.pk)
        if job.status != IngestionJob.Status.READY:
            raise ValidationError("This upload was already applied or discarded.")
        offering = CourseOffering.objects.select_for_update().select_related("course__program", "term").get(pk=job.offering_id)
        ensure_term_open(offering)

        draft = ReviewDraft.from_json(job.result["draft"])
        po_set = active_po_set(offering.course.program)
        pos_by_number = {po.number: po for po in po_set.outcomes.all()}
        problems = check_draft(draft, set(pos_by_number))
        if problems:
            raise ValidationError(problems)

        has_setup = offering.learning_outcomes.exists() or offering.assessments.exists()
        if has_setup:
            if offering_has_grades(offering):
                raise ValidationError(
                    "This course already has grades, so its setup can't be replaced "
                    "from a syllabus. Edit the setup by hand instead."
                )
            if not replace:
                raise ValidationError(
                    "This course already has a setup. Tick “Replace the current learning outcomes…” to replace it."
                )
            before = setup_snapshot(offering)
            offering.assessments.all().delete()  # cascades: weights, empty grade rows
            offering.learning_outcomes.all().delete()  # cascades: LO→PO weights
            audit.record(user, "setup.replace", offering, before=before, after=None, offering=offering)

        los = LearningOutcome.objects.bulk_create(
            [
                LearningOutcome(
                    offering=offering,
                    number=lo.number,
                    description=lo.description,
                    source=Source.MANUAL if lo.key.startswith("n") else Source.SYLLABUS,
                )
                for lo in draft.los
            ]
        )
        lo_by_key = {d.key: obj for d, obj in zip(draft.los, los, strict=True)}

        assessments = Assessment.objects.bulk_create(
            [
                Assessment(
                    offering=offering,
                    name=a.name.strip(),
                    kind=a.kind,
                    max_score=a.max_score,
                    course_weight=a.course_weight,
                    position=i,
                )
                for i, a in enumerate(draft.assessments)
            ]
        )
        a_by_key = {d.key: obj for d, obj in zip(draft.assessments, assessments, strict=True)}

        AssessmentLOWeight.objects.bulk_create(
            [
                AssessmentLOWeight(assessment=a_by_key[c.assessment_key], learning_outcome=lo_by_key[c.lo_key], weight=c.weight)
                for c in draft.a_lo
            ]
        )
        LOPOWeight.objects.bulk_create(
            [
                LOPOWeight(
                    learning_outcome=lo_by_key[c.lo_key],
                    program_outcome=pos_by_number[c.po_number],
                    weight=c.weight,
                    source=LOPO_SOURCE[c.origin],
                    rationale=c.rationale if c.origin == Origin.AI_SUGGESTED else "",
                )
                for c in draft.lo_po
            ]
        )

        offering.syllabus = job.file.name
        offering.save(update_fields=["syllabus"])
        job.status = IngestionJob.Status.APPLIED
        job.applied_at = timezone.now()
        job.save(update_fields=["status", "applied_at", "updated_at"])

        after = draft.to_json()
        after.pop("meta", None)
        after["job_id"] = job.pk
        after["file"] = job.original_filename
        audit.record(user, "syllabus.apply", offering, after=after, offering=offering)
    return offering


def discard_job(user, job: IngestionJob) -> IngestionJob:
    with transaction.atomic():
        job = IngestionJob.objects.select_for_update().get(pk=job.pk)
        if job.status == IngestionJob.Status.APPLIED:
            raise ValidationError("This upload was already applied. Change the setup on the course pages.")
        if job.status == IngestionJob.Status.DISCARDED:
            return job
        job.status = IngestionJob.Status.DISCARDED
        job.save(update_fields=["status", "updated_at"])
        audit.record(user, "syllabus.discard", job, offering=job.offering)
    return job


def save_review(user, job: IngestionJob, draft: ReviewDraft) -> IngestionJob:
    """Store the edited draft on the job. Not audited: the draft isn't course data, and the audit
    trail records what Apply writes. Locks the job so a Save and an Apply in two tabs can't interleave."""
    with transaction.atomic():
        job = IngestionJob.objects.select_for_update().get(pk=job.pk)
        if job.status != IngestionJob.Status.READY:
            raise ValidationError(f"This upload can no longer be edited (it is {job.get_status_display().lower()}).")
        job.result = {**(job.result or {}), "draft": draft.to_json()}  # keeps the raw extraction and prompt version
        job.warnings = list(draft.warnings)
        job.save(update_fields=["result", "warnings", "updated_at"])
    return job
