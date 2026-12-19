"""Class- and program-level numbers. Always averages of per-student engine results,
never a separate formula on pooled grades (spec §2.5)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from django.conf import settings
from django.db.models import Sum

from apps.accounts.models import ProgramMembership, User
from apps.catalog.models import Course, CourseOffering, Enrollment, ProgramOutcome, ProgramOutcomeSet, Term
from apps.catalog.selectors import active_po_set
from apps.outcomes.models import LOPOWeight

from . import snapshots
from .engine import ZERO, NodeScore, compute_student_profile
from .loaders import load_offering_inputs, load_student_inputs

BUCKETS = 10
NO_EVIDENCE = NodeScore(score=None, coverage=ZERO)


def mean(values: list[Decimal]) -> Decimal | None:
    return None if not values else sum(values, ZERO) / Decimal(len(values))


def bucket_of(score: Decimal) -> int:
    """0..9. 100 belongs to the top bucket."""
    return min(int(score // 10), BUCKETS - 1)


@dataclass(frozen=True)
class StudentLORow:
    enrollment_id: int
    student_id: int
    student_number: str | None
    name: str
    scores: dict[int, NodeScore]  # lo_id -> NodeScore


@dataclass(frozen=True)
class LOStats:
    lo_id: int
    number: int
    description: str
    mean: Decimal | None
    n: int
    histogram: tuple[int, ...] = field(default=(0,) * BUCKETS)

    @property
    def histogram_heights(self) -> list[int]:
        top = max(self.histogram) or 1
        return [round(100 * c / top) for c in self.histogram]


@dataclass(frozen=True)
class POContribution:
    po_id: int
    number: int
    short_name: str
    mean: Decimal | None
    n: int


@dataclass(frozen=True)
class ClassLOSummary:
    los: list[LOStats]
    rows: list[StudentLORow]
    po_contribution: list[POContribution]
    enrolled: int


def class_lo_summary(offering) -> ClassLOSummary:
    los = list(offering.learning_outcomes.order_by("number"))
    enrollments = list(
        offering.enrollments.filter(status=Enrollment.Status.ENROLLED)
        .select_related("student")
        .order_by("student__student_number", "student__last_name", "student__first_name")
    )
    inputs = load_offering_inputs(offering)

    rows: list[StudentLORow] = []
    lo_values: dict[int, list[Decimal]] = {lo.id: [] for lo in los}
    po_values: dict[int, list[Decimal]] = defaultdict(list)

    for enr in enrollments:
        off_inputs = inputs.get(enr.id)
        profile = compute_student_profile([off_inputs]) if off_inputs else None
        scores: dict[int, NodeScore] = {}
        for lo in los:
            ns = profile.lo_scores.get((offering.id, lo.id), NO_EVIDENCE) if profile else NO_EVIDENCE
            scores[lo.id] = ns
            if ns.score is not None:
                lo_values[lo.id].append(ns.score)
        if profile:
            for po_id, ns in profile.po_scores.items():
                if ns.score is not None:
                    po_values[po_id].append(ns.score)
        rows.append(
            StudentLORow(
                enrollment_id=enr.id,
                student_id=enr.student_id,
                student_number=enr.student.student_number,
                name=enr.student.get_full_name(),
                scores=scores,
            )
        )

    stats = []
    for lo in los:
        values = lo_values[lo.id]
        counts = [0] * BUCKETS
        for v in values:
            counts[bucket_of(v)] += 1
        stats.append(
            LOStats(
                lo_id=lo.id,
                number=lo.number,
                description=lo.description,
                mean=mean(values),
                n=len(values),
                histogram=tuple(counts),
            )
        )

    pos = ProgramOutcome.objects.filter(lo_weights__learning_outcome__offering=offering).distinct().order_by("number")
    contribution = [
        POContribution(
            po_id=po.id,
            number=po.number,
            short_name=po.short_name,
            mean=mean(po_values.get(po.id, [])),
            n=len(po_values.get(po.id, [])),
        )
        for po in pos
    ]
    return ClassLOSummary(los=stats, rows=rows, po_contribution=contribution, enrolled=len(enrollments))


@dataclass(frozen=True)
class POSummary:
    po: ProgramOutcome
    mean: Decimal | None
    n_evidence: int  # bu PO için herhangi bir puanı olan öğrenci sayısı
    n_attaining: int  # bunlardan puanı >= eşik olanlar

    @property
    def rate(self) -> Decimal | None:
        """Başarı oranı (P11), 0..1. Kimsenin kanıtı yoksa None."""
        if self.n_evidence == 0:
            return None
        return Decimal(self.n_attaining) / Decimal(self.n_evidence)


def program_po_summary(program, *, terms, include_open_terms, cohort: int | None = None) -> list[POSummary]:
    """Programın aktif PO setindeki her PO için, `terms` içindeki en son döneme kadar
    öğrencilerin kümülatif PO puanlarının ortalaması."""
    terms = list(terms)
    try:
        pos = list(active_po_set(program).outcomes.all())
    except ProgramOutcomeSet.DoesNotExist:
        return []
    if not terms:
        return [POSummary(po=po, mean=None, n_evidence=0, n_attaining=0) for po in pos]
    up_to_term = max(terms, key=lambda t: t.starts_on)
    if getattr(settings, "USE_SCORE_SNAPSHOTS", True) and (include_open_terms or up_to_term.status == Term.Status.CLOSED):
        totals = snapshots.read_po_totals(program.pk, term_id=up_to_term.pk, cohort=cohort)
        result = []
        for po in pos:
            scored, attaining, avg = totals.get(po.id, (0, 0, None))
            result.append(POSummary(po=po, mean=avg, n_evidence=scored, n_attaining=attaining))
        return result
    threshold = program.attainment_threshold

    # Tek filter çağrısı: rol ve kohort aynı membership satırına bağlanır.
    membership = {
        "memberships__program": program,
        "memberships__role": ProgramMembership.Role.STUDENT,
    }
    if cohort is not None:
        membership["memberships__cohort_year"] = cohort
    students = User.objects.filter(**membership)

    values: dict[int, list[Decimal]] = {po.id: [] for po in pos}
    for student in students.distinct().order_by("pk").iterator():
        inputs = load_student_inputs(student, include_open_terms=include_open_terms, up_to_term=up_to_term)
        if not inputs:
            continue
        profile = compute_student_profile(inputs)
        for po in pos:
            ns = profile.po_scores.get(po.id)
            if ns is not None and ns.score is not None:
                values[po.id].append(ns.score)

    return [
        POSummary(
            po=po,
            mean=mean(values[po.id]),
            n_evidence=len(values[po.id]),
            n_attaining=sum(1 for v in values[po.id] if v >= threshold),
        )
        for po in pos
    ]


MIN_PO_COVERAGE = 6  # a PO whose column total is below this is "under-covered" (see S7-01 notes)


@dataclass(frozen=True)
class CoverageCell:
    po_id: int
    value: int  # Σ LO→PO weight of this course for this PO; 0 = no link
    level: int  # 0..4, colour step relative to the largest cell in the table


@dataclass(frozen=True)
class CoverageTotal:
    po: ProgramOutcome
    value: int
    course_count: int
    flags: tuple[str, ...]


@dataclass(frozen=True)
class CoverageRow:
    course: Course
    offering: CourseOffering
    cells: tuple[CoverageCell, ...]  # in PO order, one per PO
    total: int


@dataclass(frozen=True)
class CoverageMatrix:
    pos: tuple[ProgramOutcome, ...]
    rows: tuple[CoverageRow, ...]
    totals: tuple[CoverageTotal, ...]  # in PO order
    max_cell: int

    @property
    def flagged(self) -> list[CoverageTotal]:
        return [t for t in self.totals if t.flags]


def _level(value: int, max_cell: int) -> int:
    if value <= 0 or max_cell <= 0:
        return 0
    # ceil(value / max_cell * 4) with integers only: 1..4
    return min(4, (value * 4 + max_cell - 1) // max_cell)


def _flags(value: int, course_count: int) -> tuple[str, ...]:
    if course_count == 0:
        return ("Not covered by any course",)
    flags = []
    if course_count == 1:
        flags.append("Only 1 course")
    if value < MIN_PO_COVERAGE:
        flags.append(f"Under-covered (total {value}, below {MIN_PO_COVERAGE})")
    return tuple(flags)


def _coverage_sums(offerings, po_set, po_ids) -> dict[int, dict[int, int]]:
    """offering id -> {po id -> summed LO->PO weight}. Read from mv_course_po_coverage when
    snapshots are on, otherwise computed live; both give the same numbers."""
    if getattr(settings, "USE_SCORE_SNAPSHOTS", True):
        return snapshots.read_coverage_by_offering([o.id for o in offerings], po_ids)
    sums = (
        LOPOWeight.objects.filter(
            learning_outcome__offering__in=offerings,
            program_outcome__po_set=po_set,
        )
        .values("learning_outcome__offering_id", "program_outcome_id")
        .annotate(total=Sum("weight"))
        .order_by()
    )
    by_offering: dict[int, dict[int, int]] = {}
    for row in sums:
        by_offering.setdefault(row["learning_outcome__offering_id"], {})[row["program_outcome_id"]] = row["total"]
    return by_offering


def coverage_matrix(program, *, terms) -> CoverageMatrix:
    """Course × PO table of summed LO→PO weights, from the latest offering of each course
    within `terms`. Mapping data only: no grades, no engine."""
    try:
        po_set = active_po_set(program)
    except ProgramOutcomeSet.DoesNotExist:
        return CoverageMatrix(pos=(), rows=(), totals=(), max_cell=0)
    pos = tuple(po_set.outcomes.all())

    offerings = (
        CourseOffering.objects.filter(course__program=program, term__in=terms)
        .select_related("course", "term")
        .order_by("course__code", "-term__starts_on", "section")
    )
    latest: dict[int, CourseOffering] = {}
    for off in offerings:
        latest.setdefault(off.course_id, off)  # first one per course = newest term, section "1"

    by_offering = _coverage_sums(list(latest.values()), po_set, [po.id for po in pos])

    max_cell = max((v for cells in by_offering.values() for v in cells.values()), default=0)

    rows = []
    for off in latest.values():
        cells = by_offering.get(off.id, {})
        rows.append(
            CoverageRow(
                course=off.course,
                offering=off,
                cells=tuple(CoverageCell(po.id, cells.get(po.id, 0), _level(cells.get(po.id, 0), max_cell)) for po in pos),
                total=sum(cells.values()),
            )
        )

    totals = []
    for po in pos:
        value = sum(by_offering.get(off.id, {}).get(po.id, 0) for off in latest.values())
        count = sum(1 for off in latest.values() if by_offering.get(off.id, {}).get(po.id, 0) > 0)
        totals.append(CoverageTotal(po=po, value=value, course_count=count, flags=_flags(value, count)))

    return CoverageMatrix(pos=pos, rows=tuple(rows), totals=tuple(totals), max_cell=max_cell)

# --- S6-05: PO attainment ---------------------------------------------------

BY_COHORT = "cohort"
BY_TERM = "term"


@dataclass(frozen=True)
class AttainmentCell:
    scored: int                    # students with a score for this PO in this column
    attaining: int                 # of those, score >= threshold
    key: str = ""                  # the column's key, so the template can build drill-down links
    label: str = ""                # the column's label, for screen-reader text

    @property
    def rate(self) -> Decimal | None:
        """0..1, or None when nobody has evidence (P12)."""
        return None if self.scored == 0 else Decimal(self.attaining) / Decimal(self.scored)


@dataclass(frozen=True)
class AttainmentColumn:
    key: str                       # "2023" or a term code like "2026F"
    label: str


@dataclass(frozen=True)
class AttainmentRow:
    po: object                     # catalog.ProgramOutcome
    cells: tuple[AttainmentCell, ...]


@dataclass(frozen=True)
class AttainmentMatrix:
    by: str
    threshold: Decimal
    columns: tuple[AttainmentColumn, ...]
    rows: tuple[AttainmentRow, ...]

    def chart_data(self, target: Decimal) -> dict:
        """Plain dict for json_script → Chart.js. Rates as percentages with 1 decimal.
        float only here, at the JSON boundary: the chart is not a place where scores are computed."""
        return {
            "labels": [f"PO {r.po.number}" for r in self.rows],
            "datasets": [{
                "label": col.label,
                "data": [None if r.cells[i].rate is None
                         else float((r.cells[i].rate * 100).quantize(Decimal("0.1")))
                         for r in self.rows],
            } for i, col in enumerate(self.columns)],
            "target": float(target),
        }


def _po_set_ids_by_cohort(program) -> callable:
    """P13 in memory: cohort_year -> set of PO ids the student is measured on."""
    sets = list(program.po_sets.prefetch_related("outcomes").order_by("-effective_from_year"))
    ids = {s.pk: {po.pk for po in s.outcomes.all()} for s in sets}

    def for_cohort(cohort_year: int) -> set[int]:
        for s in sets:
            if s.effective_from_year <= cohort_year:
                return ids[s.pk]
        return ids[sets[-1].pk] if sets else set()     # admitted before the first recorded set
    return for_cohort


def student_po_scores(program, *, by: str, terms, cohort: int | None = None
                      ) -> tuple[list[AttainmentColumn], dict[str, dict[int, dict[int, Decimal]]]]:
    """Per column, per student, the PO scores that count (P4, P9, P13 applied).
    Returns (columns, {column_key: {student_id: {po_id: score}}})."""
    if by not in (BY_COHORT, BY_TERM):
        raise ValueError(f"by must be {BY_COHORT!r} or {BY_TERM!r}")
    terms = sorted(terms, key=lambda t: t.starts_on)
    cohorts = dict(ProgramMembership.objects
                   .filter(program=program, role=ProgramMembership.Role.STUDENT)
                   .values_list("user_id", "cohort_year"))
    if cohort is not None:
        cohorts = {uid: c for uid, c in cohorts.items() if c == cohort}
    allowed_pos = _po_set_ids_by_cohort(program)

    offerings = list(CourseOffering.objects.filter(course__program=program, term__in=terms)
                     .select_related("term", "course"))
    student_of = dict(Enrollment.objects
                      .filter(offering__in=offerings, status=Enrollment.Status.ENROLLED)
                      .values_list("id", "student_id"))

    # (student_id, column_key) -> {course_id: (term.starts_on, offering_id, inputs)}
    grouped: dict[tuple[int, str], dict[int, tuple]] = defaultdict(dict)
    for off in offerings:
        for enrollment_id, inputs in load_offering_inputs(off).items():
            sid = student_of.get(enrollment_id)
            if sid not in cohorts:
                continue
            key = str(cohorts[sid]) if by == BY_COHORT else off.term.code
            attempt = (off.term.starts_on, off.pk, inputs)
            current = grouped[(sid, key)].get(off.course_id)
            if current is None or attempt[:2] > current[:2]:      # P9: latest attempt wins
                grouped[(sid, key)][off.course_id] = attempt

    scores: dict[str, dict[int, dict[int, Decimal]]] = defaultdict(dict)
    for (sid, key), by_course in grouped.items():
        profile = compute_student_profile(a[2] for a in by_course.values())
        allowed = allowed_pos(cohorts[sid])
        scores[key][sid] = {po_id: ns.score for po_id, ns in profile.po_scores.items()
                            if ns.score is not None and po_id in allowed}

    if by == BY_COHORT:
        columns = [AttainmentColumn(str(c), str(c)) for c in sorted(set(cohorts.values()))]
    else:
        columns = [AttainmentColumn(t.code, t.name) for t in terms]
    return columns, scores


def attainment_matrix(program, *, by: str, terms, threshold: Decimal | None = None,
                      cohort: int | None = None) -> AttainmentMatrix:
    threshold = program.attainment_threshold if threshold is None else threshold
    columns, scores = student_po_scores(program, by=by, terms=terms, cohort=cohort)
    pos = list(active_po_set(program).outcomes.order_by("number"))
    rows = []
    for po in pos:
        cells = []
        for col in columns:
            values = [s[po.pk] for s in scores.get(col.key, {}).values() if po.pk in s]
            cells.append(AttainmentCell(scored=len(values),
                                        attaining=sum(1 for v in values if v >= threshold),
                                        key=col.key, label=col.label))
        rows.append(AttainmentRow(po=po, cells=tuple(cells)))
    return AttainmentMatrix(by=by, threshold=threshold, columns=tuple(columns), rows=tuple(rows))


@dataclass(frozen=True)
class StudentPOScore:
    student_id: int
    score: Decimal
    attains: bool


def attainment_students(program, *, po, by: str, key: str, terms,
                        threshold: Decimal | None = None) -> list[StudentPOScore]:
    """The students behind one cell, lowest score first (the head's to-do list)."""
    threshold = program.attainment_threshold if threshold is None else threshold
    _, scores = student_po_scores(program, by=by, terms=terms)
    rows = [StudentPOScore(sid, s[po.pk], s[po.pk] >= threshold)
            for sid, s in scores.get(key, {}).items() if po.pk in s]
    return sorted(rows, key=lambda r: (r.score, r.student_id))