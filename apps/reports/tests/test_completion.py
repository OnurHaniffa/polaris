# apps/reports/tests/test_completion.py
import datetime as dt

import pytest
from django.utils import timezone

from apps.catalog.models import Term
from apps.catalog.selectors import setup_status
from apps.core.tests.factories import (
    AssessmentFactory,
    AssessmentLOWeightFactory,
    CourseFactory,
    EnrollmentFactory,
    LearningOutcomeFactory,
    LOPOWeightFactory,
    OfferingFactory,
    ProgramFactory,
    ProgramOutcomeFactory,
    ProgramOutcomeSetFactory,
    TermFactory,
)
from apps.reports.selectors import completion_rows, completion_term

pytestmark = pytest.mark.django_db


@pytest.fixture
def setting():
    program = ProgramFactory(code="TST")
    po_set = ProgramOutcomeSetFactory(program=program, label="2023", effective_from_year=2020, is_active=True)
    po = ProgramOutcomeFactory(po_set=po_set, number=1, short_name="Maths", description="x")
    term = TermFactory(
        code="2026F",
        name="Fall 2026",
        starts_on=dt.date(2026, 9, 14),
        ends_on=dt.date(2027, 1, 22),
        status=Term.Status.OPEN,
    )
    complete = OfferingFactory(course=CourseFactory(program=program, code="CSE 101"), term=term)
    lo = LearningOutcomeFactory(offering=complete, number=1, description="LO 1")
    mid = AssessmentFactory(offering=complete, name="Midterm", kind="midterm", published_at=timezone.now())
    AssessmentFactory(offering=complete, name="Final", kind="final")
    AssessmentLOWeightFactory(assessment=mid, learning_outcome=lo, weight=100)
    LOPOWeightFactory(learning_outcome=lo, program_outcome=po, weight=3)
    for _ in range(3):
        EnrollmentFactory(offering=complete)
    EnrollmentFactory(offering=complete, status="dropped")
    empty = OfferingFactory(course=CourseFactory(program=program, code="CSE 102"), term=term)
    return program, term, complete, empty


def test_counts_and_flags(setting):
    program, term, complete, empty = setting
    rows = {r.offering.pk: r for r in completion_rows(program, term)}

    a = rows[complete.pk]
    assert (a.n_students, a.n_assessments, a.n_published) == (3, 2, 1)
    assert a.mapping_complete is True
    assert a.fully_published is False
    assert str(a.published_share) == "0.5"

    b = rows[empty.pk]
    assert (b.n_students, b.n_assessments, b.n_published) == (0, 0, 0)
    assert b.mapping_complete is False
    assert b.fully_published is False


def test_agrees_with_setup_status(setting):
    program, term, *_ = setting
    for row in completion_rows(program, term):
        status = setup_status(row.offering)
        assert row.has_los == status.has_los
        assert row.has_assessment_lo == status.has_assessment_lo
        assert row.has_lo_po == status.has_lo_po
        assert row.n_published == status.published_count
        assert row.n_assessments == status.assessment_count


def test_query_count_is_constant(setting, django_assert_max_num_queries):
    program, term, *_ = setting
    for i in range(10):
        OfferingFactory(course=CourseFactory(program=program, code=f"CSE {200 + i}"), term=term)

    with django_assert_max_num_queries(2):  # offerings + prefetched instructors
        rows = completion_rows(program, term)
        [list(r.offering.instructors.all()) for r in rows]


def test_completion_term_prefers_open_term(setting):
    TermFactory(
        code="2026S",
        name="Spring 2026",
        starts_on=dt.date(2026, 2, 9),
        ends_on=dt.date(2026, 6, 5),
        status=Term.Status.CLOSED,
    )

    assert completion_term().code == "2026F"
