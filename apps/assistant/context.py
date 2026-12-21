"""The page data Ask POlaris gets. Course setup and summed mapping weights only: this module must never
read enrollments, grades, scores or user records (spec D11; enforced by tests/test_context.py)."""

from apps.catalog.models import ProgramOutcomeSet, Term
from apps.catalog.selectors import active_po_set
from apps.outcomes.models import AssessmentLOWeight, LOPOWeight
from apps.scoring.aggregates import coverage_matrix


def _po_lines(program) -> list[str]:
    try:
        pos = active_po_set(program).outcomes.order_by("number")
    except ProgramOutcomeSet.DoesNotExist:
        return ["(This program has no active PO list yet.)"]
    return [f"- PO {po.number} {po.short_name}: {po.description}" for po in pos]


def offering_context(offering) -> str:
    course, term = offering.course, offering.term
    los = list(offering.learning_outcomes.order_by("number"))
    assessments = list(offering.assessments.all())
    lines = [
        f"Page: course offering {course.code} {course.title}, {term.name} (term {term.get_status_display().lower()}).",
        "",
        "Learning outcomes:",
        *([f"- LO {lo.number}: {lo.description}" for lo in los] or ["- none yet"]),
        "",
        "Assessments (weight in the course grade):",
    ]
    for a in assessments:
        weight = f"{a.course_weight:g}%" if a.course_weight is not None else "no weight set"
        state = "published" if a.published_at else "draft"
        lines.append(f"- {a.name} ({a.get_kind_display().lower()}): {weight}, {state}")
    if not assessments:
        lines.append("- none yet")

    lines += ["", "Assessment → LO weights (percent):"]
    a_lo = AssessmentLOWeight.objects.filter(assessment__offering=offering).select_related("assessment", "learning_outcome")
    a_lo = sorted(a_lo, key=lambda w: (w.assessment.position, w.assessment.pk, w.learning_outcome.number))
    lines += [f"- {w.assessment.name} → LO {w.learning_outcome.number}: {w.weight:g}" for w in a_lo] or ["- none yet"]

    lines += ["", "LO → PO weights (1-5):"]
    lo_po = LOPOWeight.objects.filter(learning_outcome__offering=offering).select_related("learning_outcome", "program_outcome")
    lo_po = sorted(lo_po, key=lambda w: (w.learning_outcome.number, w.program_outcome.number))
    lines += [
        f"- LO {w.learning_outcome.number} → PO {w.program_outcome.number} ({w.program_outcome.short_name}): {w.weight}"
        for w in lo_po
    ] or ["- none yet"]

    lines += ["", "Program outcomes of this program:", *_po_lines(course.program)]
    return "\n".join(lines)


def program_context(program) -> str:
    matrix = coverage_matrix(program, terms=Term.objects.all())
    lines = [
        f"Page: department coverage for {program.code} {program.name}. Latest offering of each course; each number "
        "is the sum of that course's LO→PO weights for the PO.",
        f"Attainment threshold: {program.attainment_threshold:g}%.",
        "",
        "Program outcomes:",
        *_po_lines(program),
        "",
        "Coverage per course (PO: summed weight, links with 0 left out):",
    ]
    for row in matrix.rows:
        cells = [f"PO {po.number}: {cell.value}" for po, cell in zip(matrix.pos, row.cells, strict=True) if cell.value]
        label = f"{row.course.code} {row.course.title} ({row.offering.term.name})"
        lines.append(f"- {label}: {', '.join(cells) or 'no LO→PO links yet'}")
    if not matrix.rows:
        lines.append("- no course offerings yet")

    lines += ["", "PO totals across courses:"]
    for total in matrix.totals:
        flags = f" (flags: {'; '.join(total.flags)})" if total.flags else ""
        lines.append(f"- PO {total.po.number}: {total.value} from {total.course_count} course(s){flags}")
    return "\n".join(lines)
