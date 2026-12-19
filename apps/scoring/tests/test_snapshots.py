from decimal import Decimal

import pytest
from django.db import connection

from apps.catalog.models import Enrollment
from apps.catalog.selectors import po_set_for_student
from apps.core.tests.scenarios import elif_scenario, small_department
from apps.scoring.engine import compute_student_profile
from apps.scoring.loaders import load_student_inputs
from apps.scoring.models import StudentLOScore, StudentPOScore
from apps.scoring.snapshots import read_attainment, read_coverage, refresh_views, snapshot_offering

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def snapshots_on(settings):
    settings.USE_SCORE_SNAPSHOTS = True


def test_elif_snapshot_matches_slide():
    s = elif_scenario()
    snapshot_offering(s.offering)
    po = dict(StudentPOScore.objects.filter(student=s.student, scope="cumulative").values_list("program_outcome_id", "score"))
    assert round(po[s.po1.id], 1) == Decimal("85.0")
    assert round(po[s.po2.id], 1) == Decimal("82.9")
    lo = dict(StudentLOScore.objects.filter(enrollment__student=s.student).values_list("learning_outcome_id", "score"))
    assert round(lo[s.lo1.id], 1) == Decimal("86.0")
    assert round(lo[s.lo2.id], 1) == Decimal("82.9")


def test_snapshot_equals_live_engine_for_every_student():
    data = small_department()
    for offering in data.offerings:
        snapshot_offering(offering)
    for student in data.students:
        po_ids = set(po_set_for_student(student, data.program).outcomes.values_list("id", flat=True))
        live = compute_student_profile(load_student_inputs(student)).po_scores
        stored = {r.program_outcome_id: r for r in StudentPOScore.objects.filter(student=student, scope="cumulative")}
        assert set(stored) == {p for p in live if p in po_ids}
        for po_id, row in stored.items():
            expected = live[po_id]
            if expected.score is None:
                assert row.score is None
            else:
                assert abs(row.score - expected.score) < Decimal("1e-15")
            assert abs(row.coverage - expected.coverage) < Decimal("1e-15")


def test_refresh_is_idempotent():
    s = elif_scenario()
    snapshot_offering(s.offering)
    first = list(StudentPOScore.objects.values_list("program_outcome_id", "scope", "score"))
    snapshot_offering(s.offering)
    second = list(StudentPOScore.objects.values_list("program_outcome_id", "scope", "score"))
    assert sorted(first, key=str) == sorted(second, key=str)
    assert StudentLOScore.objects.count() == 2


def test_term_scope_rows_exist_for_each_term_with_enrollment():
    s = elif_scenario()
    snapshot_offering(s.offering)
    term_rows = StudentPOScore.objects.filter(student=s.student, scope="term")
    assert set(term_rows.values_list("term_id", flat=True)) == {s.offering.term_id}


def test_dropped_student_rows_are_removed():
    s = elif_scenario()
    snapshot_offering(s.offering)
    assert StudentLOScore.objects.filter(enrollment=s.enrollment).exists()
    Enrollment.objects.filter(pk=s.enrollment.pk).update(status=Enrollment.Status.DROPPED)
    snapshot_offering(s.offering)
    assert not StudentLOScore.objects.filter(enrollment=s.enrollment).exists()
    assert not StudentPOScore.objects.filter(student=s.student).exists()


def test_coverage_view_sums_lo_po_weights():
    s = elif_scenario()
    refresh_views()
    cov = read_coverage(s.program.id, term_ids=[s.offering.term_id])
    # Elif's slide: LO1->PO1 weight 4, LO2->PO1 weight 2, LO2->PO2 weight 5
    assert cov[(s.offering.id, s.po1.id)] == Decimal("6")
    assert cov[(s.offering.id, s.po2.id)] == Decimal("5")


def test_attainment_view_counts_against_threshold():
    s = elif_scenario()
    snapshot_offering(s.offering)
    refresh_views()
    cells = read_attainment(s.program.id, term_ids=[s.offering.term_id], by="term")
    cell = cells[(s.po1.id, s.offering.term_id)]
    assert cell.students_scored == 1
    assert cell.students_attaining == 1  # 85.0 >= threshold
    assert cell.rate == Decimal("1")


def test_both_views_have_unique_index_for_concurrent_refresh():
    with connection.cursor() as cur:
        cur.execute("SELECT indexname FROM pg_indexes WHERE tablename IN ('mv_course_po_coverage', 'mv_po_attainment')")
        names = {row[0] for row in cur.fetchall()}
    assert {"mv_course_po_coverage_key", "mv_po_attainment_key"} <= names


def test_publish_triggers_snapshot_refresh():
    from apps.grading.services import publish_assessment

    s = elif_scenario(published=False)
    assert not StudentPOScore.objects.filter(student=s.student).exists()
    publish_assessment(s.instructor, s.midterm)
    publish_assessment(s.instructor, s.project)
    assert StudentPOScore.objects.filter(student=s.student, scope="cumulative").exists()


@pytest.mark.parametrize("cohort", [None, 2024, 1999])
def test_program_po_summary_from_view_equals_live(settings, cohort):
    from apps.scoring.aggregates import program_po_summary

    data = small_department()
    for offering in data.offerings:
        snapshot_offering(offering)
    refresh_views()

    settings.USE_SCORE_SNAPSHOTS = False
    live = program_po_summary(data.program, terms=[data.term], include_open_terms=True, cohort=cohort)
    settings.USE_SCORE_SNAPSHOTS = True
    fast = program_po_summary(data.program, terms=[data.term], include_open_terms=True, cohort=cohort)

    assert [(r.po.id, r.n_evidence, r.n_attaining) for r in fast] == [(r.po.id, r.n_evidence, r.n_attaining) for r in live]
    for a, b in zip(fast, live, strict=True):
        if b.mean is None:
            assert a.mean is None
        else:
            assert abs(a.mean - b.mean) < Decimal("1e-10")


def test_coverage_matrix_from_view_equals_live(settings):
    from apps.scoring.aggregates import coverage_matrix

    s = elif_scenario()
    refresh_views()

    def shape(m):
        rows = [(r.course.pk, tuple(c.value for c in r.cells), tuple(c.level for c in r.cells), r.total) for r in m.rows]
        return rows, [(t.value, t.course_count, t.flags) for t in m.totals], m.max_cell

    settings.USE_SCORE_SNAPSHOTS = False
    live = shape(coverage_matrix(s.program, terms=[s.offering.term]))
    settings.USE_SCORE_SNAPSHOTS = True
    fast = shape(coverage_matrix(s.program, terms=[s.offering.term]))

    assert live[0], "scenario should produce at least one row"
    assert fast == live
