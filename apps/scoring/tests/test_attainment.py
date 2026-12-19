# apps/scoring/tests/test_attainment.py
import datetime as dt
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.models import ProgramMembership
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
    ProgramOutcomeFactory,
    ProgramOutcomeSetFactory,
    TermFactory,
    UserFactory,
)
from apps.core.tests.scenarios import small_department
from apps.scoring.aggregates import attainment_matrix, attainment_students, student_po_scores
from apps.scoring.engine import compute_student_profile
from apps.scoring.loaders import load_student_inputs


def one_assessment_course(program, term, po, *, course=None):
    """An offering whose single assessment feeds a single LO linked to `po` with weight 3.
    A student's PO score is then exactly their published mark."""
    off = OfferingFactory(course=course or CourseFactory(program=program), term=term)
    a = AssessmentFactory(offering=off, max_score=Decimal("100"), published_at=timezone.now())
    lo = LearningOutcomeFactory(offering=off, number=1)
    AssessmentLOWeightFactory(assessment=a, learning_outcome=lo, weight=Decimal("100"))
    LOPOWeightFactory(learning_outcome=lo, program_outcome=po, weight=3)
    return off, a


def student(program, cohort):
    u = UserFactory()
    MembershipFactory(user=u, program=program, role=ProgramMembership.Role.STUDENT, cohort_year=cohort)
    return u


def grade(off, a, user, mark):
    e = EnrollmentFactory(offering=off, student=user)
    GradeFactory(assessment=a, enrollment=e, score=Decimal(mark), published_score=Decimal(mark))
    return e


def fall_term(status):
    return TermFactory(code="2026F", starts_on=dt.date(2026, 9, 14), ends_on=dt.date(2027, 1, 22), status=status)


@pytest.fixture
def dept(db):
    term = TermFactory(code="2026S", starts_on=dt.date(2026, 2, 9), ends_on=dt.date(2026, 6, 5), status=Term.Status.CLOSED)
    off0 = OfferingFactory(term=term)
    program = off0.course.program
    program.attainment_threshold = Decimal("60")
    program.save()
    po_set = ProgramOutcomeSetFactory(program=program, is_active=True, effective_from_year=2020)
    po1 = ProgramOutcomeFactory(po_set=po_set, number=1)
    po2 = ProgramOutcomeFactory(po_set=po_set, number=2)
    return program, term, po1, po2


def test_ten_students_six_above_threshold_is_60_percent(dept):
    program, term, po1, po2 = dept
    off, a = one_assessment_course(program, term, po1)
    for mark in [70, 75, 80, 85, 90, 60, 59, 40, 30, 20]:
        grade(off, a, student(program, 2023), mark)
    m = attainment_matrix(program, by="cohort", terms=[term])
    cell = m.rows[0].cells[0]
    assert (cell.scored, cell.attaining, cell.rate) == (10, 6, Decimal("0.6"))
    assert m.rows[1].cells[0].rate is None


def test_draft_grades_do_not_count(dept):
    program, term, po1, _ = dept
    off, a = one_assessment_course(program, term, po1)
    e = EnrollmentFactory(offering=off, student=student(program, 2023))
    GradeFactory(assessment=a, enrollment=e, score=Decimal("90"), published_score=None)
    assert attainment_matrix(program, by="cohort", terms=[term]).rows[0].cells[0].scored == 0


def test_cohorts_become_columns(dept):
    program, term, po1, _ = dept
    off, a = one_assessment_course(program, term, po1)
    grade(off, a, student(program, 2023), 80)
    grade(off, a, student(program, 2024), 50)
    m = attainment_matrix(program, by="cohort", terms=[term])
    assert [c.key for c in m.columns] == ["2023", "2024"]
    assert [c.rate for c in m.rows[0].cells] == [Decimal(1), Decimal(0)]


def test_by_term_scores_each_term_alone(dept):
    program, spring, po1, _ = dept
    fall = fall_term(Term.Status.OPEN)
    s = student(program, 2023)
    off1, a1 = one_assessment_course(program, spring, po1)
    off2, a2 = one_assessment_course(program, fall, po1)
    grade(off1, a1, s, 90)
    grade(off2, a2, s, 40)
    m = attainment_matrix(program, by="term", terms=[fall, spring])
    assert [c.key for c in m.columns] == ["2026S", "2026F"]
    assert [c.attaining for c in m.rows[0].cells] == [1, 0]


def test_retake_latest_attempt_counts_in_cohort_view(dept):
    program, spring, po1, _ = dept
    fall = fall_term(Term.Status.CLOSED)
    course = CourseFactory(program=program)
    s = student(program, 2023)
    off1, a1 = one_assessment_course(program, spring, po1, course=course)
    off2, a2 = one_assessment_course(program, fall, po1, course=course)
    grade(off1, a1, s, 30)
    grade(off2, a2, s, 75)
    _, scores = student_po_scores(program, by="cohort", terms=[spring, fall])
    assert scores["2023"][s.pk][po1.pk] == Decimal("75")


def test_older_cohort_measured_on_its_own_po_set(dept):
    program, term, po1, _ = dept
    po1.po_set.effective_from_year = 2024
    po1.po_set.save()
    old_set = ProgramOutcomeSetFactory(program=program, is_active=False, effective_from_year=2015)
    ProgramOutcomeFactory(po_set=old_set, number=1)
    off, a = one_assessment_course(program, term, po1)
    grade(off, a, student(program, 2022), 90)
    grade(off, a, student(program, 2024), 90)
    m = attainment_matrix(program, by="cohort", terms=[term])
    assert [c.scored for c in m.rows[0].cells] == [0, 1]


def test_matches_per_student_loader_on_seed_data(db):
    dept_data = small_department()
    program = dept_data.program
    terms = list(Term.objects.all())
    _, scores = student_po_scores(program, by="cohort", terms=terms)
    flat = {sid: s for col in scores.values() for sid, s in col.items()}
    for s in dept_data.students:
        profile = compute_student_profile(load_student_inputs(s, include_open_terms=True))
        expected = {po: ns.score for po, ns in profile.po_scores.items() if ns.score is not None}
        assert flat.get(s.pk, {}) == expected


def test_drill_down_lists_lowest_first(dept):
    program, term, po1, _ = dept
    off, a = one_assessment_course(program, term, po1)
    grade(off, a, student(program, 2023), 80)
    low = student(program, 2023)
    grade(off, a, low, 45)
    rows = attainment_students(program, po=po1, by="cohort", key="2023", terms=[term])
    assert [(r.student_id, r.attains) for r in rows][0] == (low.pk, False)
    assert [r.score for r in rows] == [Decimal("45"), Decimal("80")]


def test_query_count_does_not_grow_with_students(dept, django_assert_max_num_queries):
    program, term, po1, _ = dept
    off, a = one_assessment_course(program, term, po1)
    for i in range(40):
        grade(off, a, student(program, 2023), 50 + i)
    with django_assert_max_num_queries(20):
        attainment_matrix(program, by="cohort", terms=[term])


def test_cohort_filter_counts_only_that_cohort(dept):
    program, term, po1, _ = dept
    off, a = one_assessment_course(program, term, po1)
    grade(off, a, student(program, 2023), 80)
    grade(off, a, student(program, 2024), 50)

    everyone = attainment_matrix(program, by="term", terms=[term]).rows[0].cells[0]
    only_2023 = attainment_matrix(program, by="term", terms=[term], cohort=2023).rows[0].cells[0]

    assert (everyone.scored, everyone.attaining) == (2, 1)
    assert (only_2023.scored, only_2023.attaining) == (1, 1)


def test_attainment_students_respects_cohort(dept):
    program, term, po1, _ = dept
    off, a = one_assessment_course(program, term, po1)
    s2023 = student(program, 2023)
    grade(off, a, s2023, 80)
    grade(off, a, student(program, 2024), 50)

    rows = attainment_students(program, po=po1, by="term", key="2026S", terms=[term], cohort=2023)

    assert [r.student_id for r in rows] == [s2023.pk]


def test_cohort_filter_counts_only_that_cohorts_students(dept):
    program, term, po1, po2 = dept
    off, a = one_assessment_course(program, term, po1)
    grade(off, a, student(program, 2023), 80)
    grade(off, a, student(program, 2024), 40)

    everyone = attainment_matrix(program, by="cohort", terms=[term])
    only_2023 = attainment_matrix(program, by="term", terms=[term], cohort=2023)

    assert sum(c.scored for c in everyone.rows[0].cells) == 2
    assert len(only_2023.rows[0].cells) == 1          # one term column
    assert only_2023.rows[0].cells[0].scored == 1     # the 2024 student is excluded
    assert only_2023.rows[0].cells[0].attaining == 1   # 80 >= threshold 60
