"""T1.5 AC 2: three terms → three points per PO, each equal to a hand-computed cumulative value."""

import datetime as dt
from decimal import Decimal

import pytest

from apps.catalog.models import Term
from apps.core.tests.factories import (
    AssessmentFactory,
    AssessmentLOWeightFactory,
    CourseFactory,
    EnrollmentFactory,
    GradeFactory,
    LearningOutcomeFactory,
    LOPOWeightFactory,
    MembershipFactory,
    OfferingFactory,
    ProgramFactory,
    ProgramOutcomeFactory,
    ProgramOutcomeSetFactory,
    TermFactory,
    UserFactory,
)
from apps.reports.selectors import student_trend

pytestmark = pytest.mark.django_db


def test_three_term_cumulative_trend():
    program = ProgramFactory()
    po_set = ProgramOutcomeSetFactory(program=program)
    po1 = ProgramOutcomeFactory(po_set=po_set, number=1, short_name="Maths")
    po2 = ProgramOutcomeFactory(po_set=po_set, number=2, short_name="Ethics")
    student = UserFactory()
    MembershipFactory(user=student, program=program, cohort_year=2023)

    plan = [(dt.date(2024, 9, 16), 80, 3), (dt.date(2025, 2, 10), 60, 1), (dt.date(2025, 9, 15), 90, 2)]
    for i, (start, grade, weight) in enumerate(plan):
        term = TermFactory(
            code=f"T{i}", name=f"Term {i}", starts_on=start, ends_on=start + dt.timedelta(days=110), status=Term.Status.CLOSED
        )
        offering = OfferingFactory(course=CourseFactory(program=program, code=f"CSE 10{i}"), term=term)
        lo = LearningOutcomeFactory(offering=offering, number=1)
        exam = AssessmentFactory(offering=offering, name="Final", kind="final", max_score=100)
        AssessmentLOWeightFactory(assessment=exam, learning_outcome=lo, weight=100)
        LOPOWeightFactory(learning_outcome=lo, program_outcome=po1, weight=weight)
        enrollment = EnrollmentFactory(offering=offering, student=student)
        GradeFactory(assessment=exam, enrollment=enrollment, score=grade, published=True)

    trend = student_trend(student, [po1, po2])

    # Term 0: 80 → 80;  Term 1: (80×3 + 60×1) / 4 = 75;  Term 2: (240 + 60 + 90×2) / 6 = 80
    assert [t.code for t in trend.terms] == ["T0", "T1", "T2"]
    assert trend.series[po1.id] == [Decimal(80), Decimal(75), Decimal(80)]
    assert trend.series[po2.id] == [None, None, None]
