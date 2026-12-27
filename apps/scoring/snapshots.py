"""Write engine results into the snapshot tables and read the materialized views (T2.3).

Scores are computed ONLY by apps.scoring.engine. This module stores them and reads
SQL aggregates of what was stored. It never computes a score itself."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.models import ProgramMembership, User
from apps.catalog.models import CourseOffering, Enrollment, Term
from apps.catalog.selectors import po_set_for_student

from .engine import compute_student_profile
from .loaders import load_offering_inputs, load_student_inputs
from .models import StudentLOScore, StudentPOScore


def snapshot_offering(offering: CourseOffering) -> int:
    """Recompute LO rows for every enrolled student of `offering`, then their PO rows.
    Returns the number of enrolled students refreshed."""
    now = timezone.now()
    lo_rows: list[StudentLOScore] = []
    for enrollment_id, inputs in load_offering_inputs(offering).items():
        profile = compute_student_profile([inputs])
        for (_offering_id, lo_id), node in profile.lo_scores.items():
            lo_rows.append(
                StudentLOScore(
                    enrollment_id=enrollment_id,
                    learning_outcome_id=lo_id,
                    score=node.score,
                    coverage=node.coverage,
                    computed_at=now,
                )
            )

    program = offering.course.program
    with transaction.atomic():
        existing = StudentLOScore.objects.filter(enrollment__offering=offering)
        previous_students = set(existing.values_list("enrollment__student_id", flat=True))
        enrolled = set(
            Enrollment.objects.filter(offering=offering, status=Enrollment.Status.ENROLLED).values_list("student_id", flat=True)
        )
        if lo_rows:
            StudentLOScore.objects.bulk_create(
                lo_rows,
                update_conflicts=True,
                unique_fields=["enrollment", "learning_outcome"],
                update_fields=["score", "coverage", "computed_at"],
            )
        kept = {(r.enrollment_id, r.learning_outcome_id) for r in lo_rows}
        stale = [
            pk
            for pk, enrollment_id, lo_id in existing.values_list("pk", "enrollment_id", "learning_outcome_id")
            if (enrollment_id, lo_id) not in kept
        ]
        StudentLOScore.objects.filter(pk__in=stale).delete()
        # A student who just dropped out still needs their PO rows rewritten.
        for student_id in sorted(enrolled | previous_students):
            _snapshot_student_id(student_id, program, now)
    return len(enrolled)


def snapshot_all_students() -> int:
    """Rewrite the PO rows of every student in every program. Needed when a term opens: each
    student gets a row for the new term, enrolled in it or not, like the live engine counts them."""
    memberships = ProgramMembership.objects.filter(role=ProgramMembership.Role.STUDENT).select_related("program")
    now = timezone.now()
    count = 0
    for membership in memberships.order_by("program_id", "user_id"):
        with transaction.atomic():
            _snapshot_student_id(membership.user_id, membership.program, now)
        count += 1
    return count


def snapshot_student(student, program) -> None:
    with transaction.atomic():
        _snapshot_student_id(student.pk, program, timezone.now())


def _snapshot_student_id(student_id: int, program, now) -> None:
    student = User.objects.filter(pk=student_id).first()
    if student is None:
        return
    po_ids = set(po_set_for_student(student, program).outcomes.values_list("id", flat=True))

    rows: list[StudentPOScore] = []
    cumulative = compute_student_profile(load_student_inputs(student))
    for po_id, node in cumulative.po_scores.items():
        if po_id in po_ids:
            rows.append(
                StudentPOScore(
                    student_id=student_id,
                    program_outcome_id=po_id,
                    scope=StudentPOScore.Scope.CUMULATIVE,
                    term=None,
                    score=node.score,
                    coverage=node.coverage,
                    computed_at=now,
                )
            )

    terms = Term.objects.exclude(status=Term.Status.PLANNED).order_by("starts_on")
    for term in terms:
        profile = compute_student_profile(load_student_inputs(student, up_to_term=term))
        for po_id, node in profile.po_scores.items():
            if po_id in po_ids:
                rows.append(
                    StudentPOScore(
                        student_id=student_id,
                        program_outcome_id=po_id,
                        scope=StudentPOScore.Scope.TERM,
                        term=term,
                        score=node.score,
                        coverage=node.coverage,
                        computed_at=now,
                    )
                )

    # Replace this student's rows for this program as a whole: simpler than diffing, and the
    # surrounding transaction means readers never see a half-written student.
    StudentPOScore.objects.filter(student_id=student_id, program_outcome__po_set__program=program).delete()
    StudentPOScore.objects.bulk_create(rows)


def refresh_views() -> None:
    """Refresh both materialized views without blocking readers."""
    with connection.cursor() as cur:
        cur.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY mv_course_po_coverage")
        cur.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY mv_po_attainment")


@dataclass(frozen=True)
class AttainmentCell:
    students_scored: int
    students_attaining: int
    mean_score: Decimal | None

    @property
    def rate(self) -> Decimal | None:
        if self.students_scored == 0:
            return None
        return Decimal(self.students_attaining) / Decimal(self.students_scored)


def read_attainment(
    program_id: int, *, term_ids: list[int], cohort: int | None = None, by: str = "cohort"
) -> dict[tuple[int, int], AttainmentCell]:
    """(po_id, cohort_year or term_id) -> AttainmentCell, summing counts across the
    selected terms. `by` is "cohort" or "term"."""
    if by not in {"cohort", "term"}:
        raise ValueError("by must be 'cohort' or 'term'")
    group_col = "cohort_year" if by == "cohort" else "term_id"
    sql = f"""
        SELECT program_outcome_id, {group_col},
               SUM(students_scored), SUM(students_attaining),
               SUM(mean_score * students_scored) / NULLIF(SUM(students_scored), 0)
        FROM mv_po_attainment
        WHERE program_id = %s AND term_id = ANY(%s)
          AND (%s::int IS NULL OR cohort_year = %s::int)
        GROUP BY program_outcome_id, {group_col}
    """  # noqa: S608 - group_col comes from a fixed allow-list, values are parameters
    with connection.cursor() as cur:
        cur.execute(sql, [program_id, term_ids, cohort, cohort])
        return {
            (po_id, key): AttainmentCell(int(scored or 0), int(attaining or 0), mean)
            for po_id, key, scored, attaining, mean in cur.fetchall()
        }


def read_coverage(program_id: int, *, term_ids: list[int]) -> dict[tuple[int, int], Decimal]:
    """(offering_id, po_id) -> sum of LO->PO weights, for offerings in the given terms."""
    sql = """
        SELECT v.offering_id, v.program_outcome_id, v.total_weight
        FROM mv_course_po_coverage v
        JOIN catalog_courseoffering o ON o.id = v.offering_id
        JOIN catalog_course c         ON c.id = o.course_id
        WHERE c.program_id = %s AND o.term_id = ANY(%s)
    """
    with connection.cursor() as cur:
        cur.execute(sql, [program_id, term_ids])
        return {(off, po): Decimal(total) for off, po, total in cur.fetchall()}


def read_po_totals(program_id: int, *, term_id: int, cohort: int | None = None) -> dict[int, tuple[int, int, Decimal | None]]:
    """po_id -> (students scored, students attaining, mean score) at one term, optionally for
    one cohort. Counts add up across cohorts; the mean is weighted by the students scored."""
    sql = """
        SELECT program_outcome_id,
               SUM(students_scored), SUM(students_attaining),
               SUM(mean_score * students_scored) / NULLIF(SUM(students_scored), 0)
        FROM mv_po_attainment
        WHERE program_id = %s AND term_id = %s
          AND (%s::int IS NULL OR cohort_year = %s::int)
        GROUP BY program_outcome_id
    """
    with connection.cursor() as cur:
        cur.execute(sql, [program_id, term_id, cohort, cohort])
        return {po_id: (int(scored or 0), int(attaining or 0), mean) for po_id, scored, attaining, mean in cur.fetchall()}


def read_coverage_by_offering(offering_ids: list[int], po_ids: list[int]) -> dict[int, dict[int, int]]:
    """offering_id -> {po_id -> summed LO->PO weight}, limited to the given POs."""
    sql = """
        SELECT offering_id, program_outcome_id, total_weight
        FROM mv_course_po_coverage
        WHERE offering_id = ANY(%s) AND program_outcome_id = ANY(%s)
    """
    result: dict[int, dict[int, int]] = {}
    with connection.cursor() as cur:
        cur.execute(sql, [offering_ids, po_ids])
        for offering_id, po_id, total in cur.fetchall():
            result.setdefault(offering_id, {})[po_id] = int(total)
    return result
