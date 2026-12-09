from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile

from apps.catalog.models import Term
from apps.core.models import AuditEvent
from apps.core.tests.factories import AssessmentFactory, EnrollmentFactory, GradeFactory, LearningOutcomeFactory
from apps.grading.models import Grade
from apps.ingestion.models import IngestionJob
from apps.ingestion.services import apply_syllabus_job, check_draft, discard_job
from apps.outcomes.models import Assessment, AssessmentLOWeight, LearningOutcome, LOPOWeight, Source

from .conftest import make_draft


@pytest.fixture
def ready_job(wizard, draft):
    return IngestionJob.objects.create(
        offering=wizard.offering,
        kind=IngestionJob.Kind.SYLLABUS,
        status=IngestionJob.Status.READY,
        file=ContentFile(b"%PDF-1.4", name="x.pdf"),
        original_filename="cse311.pdf",
        created_by=wizard.instructor,
        result={"draft": draft.to_json()},
    )


def test_apply_creates_exactly_the_reviewed_setup(wizard, ready_job):
    apply_syllabus_job(wizard.instructor, ready_job)
    off = wizard.offering
    assert [(lo.number, lo.source) for lo in off.learning_outcomes.all()] == [(1, Source.SYLLABUS), (2, Source.SYLLABUS)]
    assert [(a.name, a.course_weight, a.position) for a in off.assessments.all()] == [
        ("Midterm I", Decimal("40"), 0),
        ("Project", Decimal("60"), 1),
    ]
    assert sorted(
        (w.assessment.name, w.learning_outcome.number, w.weight)
        for w in AssessmentLOWeight.objects.filter(assessment__offering=off)
    ) == [("Midterm I", 1, Decimal("40")), ("Midterm I", 2, Decimal("40")), ("Project", 2, Decimal("60"))]
    lopo = {
        (w.learning_outcome.number, w.program_outcome.number): w
        for w in LOPOWeight.objects.filter(learning_outcome__offering=off)
    }
    assert {k: (w.weight, w.source) for k, w in lopo.items()} == {
        (1, 1): (4, Source.SYLLABUS),
        (1, 2): (2, Source.AI_SUGGESTED),
        (2, 3): (5, Source.AI_SUGGESTED),
    }
    assert lopo[(1, 2)].rationale == "Design trade-offs need analysis."
    ready_job.refresh_from_db()
    assert ready_job.status == IngestionJob.Status.APPLIED and ready_job.applied_at
    off.refresh_from_db()
    assert off.syllabus.name == ready_job.file.name


def test_apply_writes_one_audit_event_with_origins(wizard, ready_job):
    apply_syllabus_job(wizard.instructor, ready_job)
    event = AuditEvent.objects.get(action="syllabus.apply")
    assert event.actor == wizard.instructor and event.offering == wizard.offering
    origins = {c["origin"] for c in event.after["a_lo"]}
    assert origins == {"derived", "document"}
    assert event.after["file"] == "cse311.pdf"


def test_failure_midway_leaves_the_course_untouched(wizard, ready_job, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("database fell over")

    monkeypatch.setattr(LOPOWeight.objects, "bulk_create", boom)
    with pytest.raises(RuntimeError):
        apply_syllabus_job(wizard.instructor, ready_job)
    assert not LearningOutcome.objects.exists()
    assert not Assessment.objects.exists()
    ready_job.refresh_from_db()
    assert ready_job.status == IngestionJob.Status.READY
    assert not AuditEvent.objects.filter(action="syllabus.apply").exists()


def test_second_apply_is_refused(wizard, ready_job):
    apply_syllabus_job(wizard.instructor, ready_job)
    with pytest.raises(ValidationError, match="already applied"):
        apply_syllabus_job(wizard.instructor, ready_job)
    assert LearningOutcome.objects.count() == 2


def test_existing_setup_needs_replace_flag(wizard, ready_job):
    LearningOutcomeFactory(offering=wizard.offering, number=1, description="Old LO")
    with pytest.raises(ValidationError, match="Tick"):
        apply_syllabus_job(wizard.instructor, ready_job)
    apply_syllabus_job(wizard.instructor, ready_job, replace=True)
    assert list(wizard.offering.learning_outcomes.values_list("description", flat=True)) == [
        "Explain design choices",
        "Apply agile practices",
    ]
    replaced = AuditEvent.objects.get(action="setup.replace")
    assert replaced.before["los"][0]["description"] == "Old LO"


def test_replace_is_refused_when_grades_exist(wizard, ready_job):
    a = AssessmentFactory(offering=wizard.offering, name="Old quiz")
    GradeFactory(assessment=a, enrollment=EnrollmentFactory(offering=wizard.offering), score=Decimal("70"))
    with pytest.raises(ValidationError, match="already has grades"):
        apply_syllabus_job(wizard.instructor, ready_job, replace=True)
    assert Assessment.objects.get().name == "Old quiz"


def test_empty_grade_rows_do_not_block_replace(wizard, ready_job):
    a = AssessmentFactory(offering=wizard.offering, name="Old quiz")
    GradeFactory(assessment=a, enrollment=EnrollmentFactory(offering=wizard.offering), score=None)
    apply_syllabus_job(wizard.instructor, ready_job, replace=True)
    assert not Grade.objects.exists()


def test_closed_term_is_refused(wizard, ready_job):
    Term.objects.filter(pk=wizard.offering.term_id).update(status=Term.Status.CLOSED)
    with pytest.raises(ValidationError, match="closed"):
        apply_syllabus_job(wizard.instructor, ready_job)


def test_manual_lo_added_in_review_is_stored_as_manual(wizard, draft):
    draft.los.append(type(draft.los[0])("n1", 3, "Write tests first"))
    job = IngestionJob.objects.create(
        offering=wizard.offering,
        kind=IngestionJob.Kind.SYLLABUS,
        status=IngestionJob.Status.READY,
        file=ContentFile(b"%PDF-1.4", name="x.pdf"),
        original_filename="x.pdf",
        created_by=wizard.instructor,
        result={"draft": draft.to_json()},
    )
    apply_syllabus_job(wizard.instructor, job)
    assert LearningOutcome.objects.get(number=3).source == Source.MANUAL


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda d: d.los.clear(), "no learning outcomes"),
        (lambda d: setattr(d.los[1], "number", 5), "1, 2, 3"),
        (lambda d: setattr(d.assessments[1], "name", "Midterm I"), "same name"),
        (lambda d: setattr(d.lo_po[0], "po_number", 9), "PO 9 is not in"),
        (lambda d: setattr(d.lo_po[0], "weight", 6), "1 to 5"),
        (lambda d: setattr(d.a_lo[0], "lo_key", "gone"), "removed row"),
    ],
)
def test_check_draft_catches_bad_drafts(mutate, message):
    d = make_draft()
    mutate(d)
    assert any(message in p for p in check_draft(d, {1, 2, 3}))


def test_check_draft_accepts_the_fixture():
    assert check_draft(make_draft(), {1, 2, 3}) == []


def test_discard_then_apply_is_refused(wizard, ready_job):
    discard_job(wizard.instructor, ready_job)
    ready_job.refresh_from_db()
    assert ready_job.status == IngestionJob.Status.DISCARDED
    with pytest.raises(ValidationError):
        apply_syllabus_job(wizard.instructor, ready_job)
    assert AuditEvent.objects.filter(action="syllabus.discard").count() == 1


def test_apply_view_saves_edits_then_applies(client, wizard, ready_job, draft):
    from django.urls import reverse

    from .test_review import _post_from

    client.force_login(wizard.instructor)
    post = _post_from(draft, wizard.po_set, **{"lopo__l1__2": "3"})
    resp = client.post(reverse("ingestion:apply", args=[ready_job.pk]), post)
    assert resp.status_code == 302
    assert resp.url == reverse("outcomes:mapping", args=[wizard.offering.pk])
    w = LOPOWeight.objects.get(learning_outcome__number=1, program_outcome__number=2)
    assert (w.weight, w.source, w.rationale) == (3, Source.MANUAL, "")
