"""Read-side helpers for report pages. Each returns plain data for one template."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, Exists, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404

from apps.accounts.models import ProgramMembership, User
from apps.accounts.permissions import can_view_offering, is_head
from apps.catalog.models import (
    CourseOffering,
    Enrollment,
    Program,
    ProgramOutcome,
    ProgramOutcomeSet,
    Term,
)
from apps.catalog.selectors import po_set_for_student, setup_status
from apps.core.models import AuditEvent
from apps.grading.models import Grade
from apps.outcomes.models import Assessment, AssessmentLOWeight, LearningOutcome, LOPOWeight
from apps.scoring.aggregates import attainment_matrix, class_lo_summary, coverage_matrix, program_po_summary
from apps.scoring.engine import (
    ZERO,
    NodeScore,
    compute_student_profile,
    contribution_by_offering,
    display,
    normalise,
)
from apps.scoring.loaders import load_offering_inputs, load_student_inputs

from .charts import profile_payload
from .history import kind_filter
from .models import ExportJob
from .summary import plain_language_summary

NO_EVIDENCE = NodeScore(score=None, coverage=ZERO)


def student_program(student: User) -> Program | None:
    membership = (
        ProgramMembership.objects.select_related("program")
        .filter(user=student, role=ProgramMembership.Role.STUDENT)
        .order_by("-cohort_year")
        .first()
    )
    return membership.program if membership else None


@dataclass(frozen=True)
class PORow:
    po: ProgramOutcome
    score: Decimal | None
    coverage: Decimal
    attained: bool | None
    course_count: int


@dataclass(frozen=True)
class CourseRow:
    offering: CourseOffering
    in_progress: bool
    superseded: bool


def _course_rows(student: User) -> list[CourseRow]:
    enrollments = list(
        Enrollment.objects.filter(student=student, status=Enrollment.Status.ENROLLED)
        .select_related("offering__course", "offering__term")
        .order_by("-offering__term__starts_on", "offering__course__code")
    )
    latest_start: dict[int, object] = {}
    for e in enrollments:
        course_id = e.offering.course_id
        start = e.offering.term.starts_on
        if course_id not in latest_start or start > latest_start[course_id]:
            latest_start[course_id] = start
    return [
        CourseRow(
            offering=e.offering,
            in_progress=e.offering.term.status != Term.Status.CLOSED,
            superseded=e.offering.term.starts_on < latest_start[e.offering.course_id],
        )
        for e in enrollments
    ]


def _chart_data(rows: list[PORow], threshold: Decimal) -> dict:
    return {
        "labels": [f"PO {r.po.number}" for r in rows],
        "names": [r.po.short_name for r in rows],
        "values": [None if r.score is None else float(display(r.score)) for r in rows],
        "states": ["none" if r.attained is None else ("attained" if r.attained else "below") for r in rows],
        "threshold": float(threshold),
    }


@dataclass(frozen=True)
class Trend:
    terms: list
    series: dict  # po_id -> one cumulative score (or None) per term


def student_trend(student: User, pos) -> Trend:
    """Cumulative PO scores at the end of each term the student was enrolled in (T1.5)."""
    terms = list(
        Term.objects.filter(
            offerings__enrollments__student=student,
            offerings__enrollments__status=Enrollment.Status.ENROLLED,
        )
        .distinct()
        .order_by("starts_on")
    )
    series = {po.id: [] for po in pos}
    for term in terms:
        profile = compute_student_profile(load_student_inputs(student, include_open_terms=True, up_to_term=term))
        for po in pos:
            node = profile.po_scores.get(po.id)
            series[po.id].append(None if node is None else node.score)
    return Trend(terms=terms, series=series)


def student_profile_context(student: User, *, viewer: User) -> dict:
    program = student_program(student)
    if program is None:
        return {
            "student": student,
            "program": None,
            "rows": [],
            "courses": [],
            "is_self": viewer == student,
            "has_any_score": False,
        }

    try:
        po_set = po_set_for_student(student, program)
    except ProgramOutcomeSet.DoesNotExist:
        return {
            "student": student,
            "program": program,
            "po_set": None,
            "rows": [],
            "courses": [],
            "is_self": viewer == student,
            "has_any_score": False,
        }
    pos = list(po_set.outcomes.all())
    profile = compute_student_profile(load_student_inputs(student, include_open_terms=True))
    threshold = program.attainment_threshold

    rows: list[PORow] = []
    for po in pos:
        ns = profile.po_scores.get(po.id, NO_EVIDENCE)
        offerings = {off_id for off_id, _lo, _w in profile.po_contributors.get(po.id, [])}
        rows.append(
            PORow(
                po=po,
                score=ns.score,
                coverage=ns.coverage,
                attained=None if ns.score is None else ns.score >= threshold,
                course_count=len(offerings),
            )
        )

    shares = contribution_by_offering(profile)
    offering_ids = {oid for per_po in shares.values() for oid in per_po}
    offerings = {o.pk: o for o in CourseOffering.objects.filter(pk__in=offering_ids).select_related("course", "term")}
    ordered = sorted(offering_ids, key=lambda oid: (offerings[oid].term.starts_on, offerings[oid].course.code))
    trend = student_trend(student, pos)

    return {
        "student": student,
        "program": program,
        "po_set": po_set,
        "threshold": threshold,
        "rows": rows,
        "chart": _chart_data(rows, threshold),
        "courses": _course_rows(student),
        "has_any_score": any(r.score is not None for r in rows),
        "is_self": viewer == student,
        # S7-04
        "pos": pos,
        "summary": plain_language_summary(profile, pos, threshold=threshold),
        "trend": trend,
        "trend_rows": [(po, trend.series[po.id]) for po in pos],
        "contribution_rows": [(offerings[oid], [shares.get(po.id, {}).get(oid) for po in pos]) for oid in ordered],
        "charts": profile_payload(pos=pos, rows=rows, shares=shares, offerings=offerings, trend=trend, threshold=threshold),
    }


@dataclass(frozen=True)
class ContributionRow:
    offering: CourseOffering
    lo: LearningOutcome
    weight: int
    lo_score: Decimal | None
    share: Decimal | None


def po_contributions(student: User, po_id: int) -> dict:
    program = student_program(student)
    if program is None:
        raise Http404
    try:
        po_set = po_set_for_student(student, program)
    except ProgramOutcomeSet.DoesNotExist as exc:
        raise Http404 from exc
    try:
        po = po_set.outcomes.get(pk=po_id)
    except ProgramOutcome.DoesNotExist as exc:
        raise Http404 from exc

    profile = compute_student_profile(load_student_inputs(student, include_open_terms=True))
    triples = profile.po_contributors.get(po.id, [])
    los = {
        lo.id: lo
        for lo in LearningOutcome.objects.filter(id__in={lo_id for _o, lo_id, _w in triples}).select_related(
            "offering__course", "offering__term"
        )
    }

    present_weight = sum(
        (Decimal(w) for off, lo_id, w in triples if profile.lo_scores.get((off, lo_id), NO_EVIDENCE).score is not None),
        ZERO,
    )
    rows = []
    for off_id, lo_id, weight in triples:
        lo_score = profile.lo_scores.get((off_id, lo_id), NO_EVIDENCE).score
        rows.append(
            ContributionRow(
                offering=los[lo_id].offering,
                lo=los[lo_id],
                weight=int(weight),
                lo_score=lo_score,
                share=None if lo_score is None or present_weight == ZERO else Decimal(weight) / present_weight,
            )
        )
    rows.sort(key=lambda r: (r.lo_score is None, -r.weight, r.offering.course.code, r.lo.number))

    ns = profile.po_scores.get(po.id, NO_EVIDENCE)
    return {
        "student": student,
        "po": po,
        "score": ns.score,
        "coverage": ns.coverage,
        "rows": rows,
        "threshold": program.attainment_threshold,
    }


@dataclass(frozen=True)
class AssessmentRow:
    assessment: Assessment
    state: str  # not_published | missing | excused | scored
    raw: Decimal | None
    normalised: Decimal | None


def student_course_context(enrollment: Enrollment) -> dict:
    offering = enrollment.offering
    assessments = list(offering.assessments.all())
    grades = {g.assessment_id: g for g in Grade.objects.filter(enrollment=enrollment)}

    rows = []
    for a in assessments:
        g = grades.get(a.id)
        if a.published_at is None:
            rows.append(AssessmentRow(a, "not_published", None, None))
        elif g is not None and g.published_is_excused:
            rows.append(AssessmentRow(a, "excused", None, None))
        elif g is None or g.published_score is None:
            rows.append(AssessmentRow(a, "missing", None, None))
        else:
            rows.append(AssessmentRow(a, "scored", g.published_score, normalise(g.published_score, a.max_score)))

    inputs = load_offering_inputs(offering).get(enrollment.id)
    lo_scores = compute_student_profile([inputs]).lo_scores if inputs else {}
    lo_rows = [(lo, lo_scores.get((offering.id, lo.id), NO_EVIDENCE)) for lo in offering.learning_outcomes.all()]

    superseded = Enrollment.objects.filter(
        student=enrollment.student,
        offering__course_id=offering.course_id,
        offering__term__starts_on__gt=offering.term.starts_on,
        status=Enrollment.Status.ENROLLED,
    ).exists()

    return {
        "offering": offering,
        "enrollment": enrollment,
        "assessment_rows": rows,
        "lo_rows": lo_rows,
        "in_progress": offering.term.status != Term.Status.CLOSED,
        "superseded": superseded,
    }


# S3-03 and S3-04 append their selectors below this line.
def course_results_context(offering: CourseOffering) -> dict:
    summary = class_lo_summary(offering)
    return {
        "offering": offering,
        "summary": summary,
        "status": setup_status(offering),
        "threshold": offering.course.program.attainment_threshold,
        "in_progress": offering.term.status != Term.Status.CLOSED,
    }


def department_context(program: Program, *, terms, include_open_terms: bool, cohort=None) -> dict:
    terms = list(terms)
    current = completion_term()
    completion = completion_rows(program, current) if current else []
    try:
        attainment = attainment_matrix(
            program,
            by="term" if cohort else "cohort",
            terms=terms,
            threshold=program.attainment_threshold,
            cohort=cohort,
        )
    except ProgramOutcomeSet.DoesNotExist:
        attainment = None
    summaries = program_po_summary(program, terms=terms, include_open_terms=include_open_terms, cohort=cohort)
    coverage = coverage_matrix(program, terms=terms)
    return {
        "program": program,
        "threshold": program.attainment_threshold,
        "summaries": summaries,
        "coverage": coverage,
        "completion_term": current,
        "completion": completion,
        "completion_done": sum(1 for r in completion if r.fully_published),
        "attainment": attainment,
        "kpis": department_kpis(summaries, coverage, completion, program.attainment_threshold),
    }


@dataclass(frozen=True)
class DepartmentKPIs:
    """The four numbers at the top of the department overview, from data the page already shows."""

    avg_score: Decimal | None  # mean of the per-PO averages in the table; POs without evidence left out
    n_pos_scored: int
    attaining: int  # Σ students at or above the threshold, over all POs (the table's bars added up)
    with_evidence: int  # Σ students with evidence, over all POs
    rate: Decimal | None  # attaining / with_evidence, as a percentage
    attention: tuple[ProgramOutcome, ...]  # flagged in the heat map, or averaging below the threshold
    published: int  # courses this term with every assessment published
    courses: int
    closest: CompletionRow | None  # the course nearest to fully published (most of its assessments out)


ONE_DECIMAL = Decimal("0.1")


def department_kpis(summaries, coverage, completion, threshold: Decimal) -> DepartmentKPIs:
    """Pure: no queries. Rounded like every displayed score (0.1, half up)."""
    means = [s.mean for s in summaries if s.mean is not None]
    attaining = sum(s.n_attaining for s in summaries)
    with_evidence = sum(s.n_evidence for s in summaries)

    attention = {t.po.number: t.po for t in coverage.flagged}
    for s in summaries:
        if s.mean is not None and s.mean < threshold:
            attention.setdefault(s.po.number, s.po)

    unfinished = [r for r in completion if not r.fully_published and r.n_published > 0]
    return DepartmentKPIs(
        avg_score=(sum(means, ZERO) / len(means)).quantize(ONE_DECIMAL, rounding=ROUND_HALF_UP) if means else None,
        n_pos_scored=len(means),
        attaining=attaining,
        with_evidence=with_evidence,
        rate=(Decimal(100 * attaining) / with_evidence).quantize(ONE_DECIMAL, rounding=ROUND_HALF_UP) if with_evidence else None,
        attention=tuple(attention[n] for n in sorted(attention)),
        published=sum(1 for r in completion if r.fully_published),
        courses=len(completion),
        closest=max(unfinished, key=lambda r: r.published_share, default=None),
    )


def completion_term() -> Term | None:
    """The term instructors are working in now: the newest open term, else the newest term."""
    return (
        Term.objects.filter(status=Term.Status.OPEN).order_by("-starts_on").first() or Term.objects.order_by("-starts_on").first()
    )


@dataclass(frozen=True)
class CompletionRow:
    offering: CourseOffering
    n_students: int
    n_assessments: int
    n_published: int
    has_los: bool
    has_assessment_lo: bool
    has_lo_po: bool

    @property
    def mapping_complete(self) -> bool:
        return self.has_los and self.has_assessment_lo and self.has_lo_po

    @property
    def fully_published(self) -> bool:
        return self.n_assessments > 0 and self.n_published == self.n_assessments

    @property
    def published_share(self) -> Decimal:
        if self.n_assessments == 0:
            return Decimal("0")
        return Decimal(self.n_published) / Decimal(self.n_assessments)


def _count(qs):
    """Correlated COUNT(*) subquery. `.order_by()` stops default ordering leaking into GROUP BY."""
    return Coalesce(
        Subquery(
            qs.order_by().values("offering").annotate(c=Count("id")).values("c"),
            output_field=IntegerField(),
        ),
        Value(0),
    )


def completion_rows(program: Program, term: Term) -> list[CompletionRow]:
    """Setup and publishing status of every offering of `program` in `term`, in one query
    (plus one for instructors). Must agree with catalog.selectors.setup_status()."""
    assessments = Assessment.objects.filter(offering=OuterRef("pk"))
    offerings = (
        CourseOffering.objects.filter(course__program=program, term=term)
        .select_related("course", "term")
        .prefetch_related("instructors")
        .annotate(
            n_students=_count(Enrollment.objects.filter(offering=OuterRef("pk"), status=Enrollment.Status.ENROLLED)),
            n_assessments=_count(assessments),
            n_published=_count(assessments.filter(published_at__isnull=False)),
            has_los=Exists(LearningOutcome.objects.filter(offering=OuterRef("pk"))),
            has_assessment_lo=Exists(AssessmentLOWeight.objects.filter(assessment__offering=OuterRef("pk"))),
            has_lo_po=Exists(LOPOWeight.objects.filter(learning_outcome__offering=OuterRef("pk"))),
        )
        .order_by("course__code", "section")
    )
    return [
        CompletionRow(
            offering=o,
            n_students=o.n_students,
            n_assessments=o.n_assessments,
            n_published=o.n_published,
            has_los=o.has_los,
            has_assessment_lo=o.has_assessment_lo,
            has_lo_po=o.has_lo_po,
        )
        for o in offerings
    ]


def export_for_user(user, export_id) -> ExportJob:
    """Only the person who asked for an export may see or download it (404 for anyone else)."""
    return get_object_or_404(ExportJob, pk=export_id, created_by=user)


def history_events(user, *, offering=None, program=None, kind=None, actor=None):
    """Audit events this user may see, newest first. Scoped to one offering or one program."""
    qs = AuditEvent.objects.select_related("actor", "offering__course", "offering__term").order_by("-created_at", "-id")
    if offering is not None:
        if not can_view_offering(user, offering):
            return qs.none()
        qs = qs.filter(offering=offering)
    elif program is not None:
        if not (user.is_superuser or is_head(user, program)):
            return qs.none()
        # Events without an offering (terms, POs, catalog) belong to the program while there is
        # only one. T2.6 must narrow this when a second program arrives.
        qs = qs.filter(Q(offering__course__program=program) | Q(offering__isnull=True))
    else:
        return qs.none()
    return filter_history(qs, kind=kind, actor=actor)


def filter_history(qs, *, kind=None, actor=None):
    """Narrow an already permission-scoped history queryset. Runs no queries itself."""
    if kind:
        qs = qs.filter(kind_filter(kind))
    if actor:
        qs = qs.filter(actor_id=actor)
    return qs


def filter_history(qs, *, kind=None, actor=None):
    """Narrow an already permission-scoped history queryset. Runs no queries itself."""
    if kind:
        qs = qs.filter(kind_filter(kind))
    if actor:
        qs = qs.filter(actor_id=actor)
    return qs


def grade_history(user, assessment, enrollment):
    """One grade cell's story, oldest first: its own events plus publishes of its assessment."""
    if not can_view_offering(user, assessment.offering):
        return AuditEvent.objects.none()
    q = Q(entity_type="assessment", entity_id=assessment.pk, action__in=["assessment.publish", "assessment.unpublish"])
    grade = Grade.objects.filter(assessment=assessment, enrollment=enrollment).only("pk").first()
    if grade is not None:
        q |= Q(entity_type="grade", entity_id=grade.pk)
    return AuditEvent.objects.filter(q).select_related("actor", "offering__course").order_by("created_at", "id")
