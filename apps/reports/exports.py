"""Course and department reports as HTML→PDF (WeasyPrint) and Excel (openpyxl).
Numbers come from the same selectors as the screens (T1.7 AC 1)."""

from __future__ import annotations

import io
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.text import slugify
from openpyxl import Workbook
from openpyxl.styles import Font

from apps.outcomes.lint import run_lint
from apps.outcomes.selectors import mapping_grid, snapshot_mapping

from .filters import DashboardFilters
from .models import ExportJob
from .selectors import course_results_context, department_context
from .snapshot import repeatable_read_snapshot

ONE_DP = Decimal("0.1")
SCORE_FORMAT = "0.0"
RATE_FORMAT = "0%"


# ---------- contexts ----------


def course_export_context(offering) -> dict:
    context = course_results_context(offering)  # offering, summary, status, threshold, in_progress
    grid = mapping_grid(offering)
    context.update(
        {
            "instructors": list(offering.instructors.all()),
            "grid": grid,
            "a_lo_rows": [(a, [grid.a_lo.get((a.id, lo.id)) for lo in grid.los]) for a in grid.assessments],
            "lo_po_rows": [(lo, [grid.lo_po.get((lo.id, po.id)) for po in grid.pos]) for lo in grid.los],
            "lint": run_lint(snapshot_mapping(offering)),
            "generated_at": timezone.localtime(),
        }
    )
    return context


def department_export_context(program, filters: DashboardFilters) -> dict:
    context = department_context(program, terms=filters.terms, include_open_terms=not filters.closed_only, cohort=filters.cohort)
    context.update({"filters": filters, "generated_at": timezone.localtime()})
    return context


# ---------- HTML and PDF ----------


def render_course_html(offering) -> str:
    return render_to_string("reports/pdf/course.html", course_export_context(offering))


def render_department_html(program, filters: DashboardFilters) -> str:
    return render_to_string("reports/pdf/department.html", department_export_context(program, filters))


def html_to_pdf(html: str) -> bytes:
    # Imported here: WeasyPrint needs Pango system libraries, which a laptop may not have.
    from weasyprint import HTML

    return HTML(string=html, base_url=str(settings.BASE_DIR)).write_pdf()


def render_course_pdf(offering) -> bytes:
    return html_to_pdf(render_course_html(offering))


def render_department_pdf(program, filters: DashboardFilters) -> bytes:
    return html_to_pdf(render_department_html(program, filters))


# ---------- Excel ----------


def _num(value: Decimal | None) -> Decimal | None:
    """Same rounding as the |score filter, but kept numeric for Excel."""
    return None if value is None else value.quantize(ONE_DP, rounding=ROUND_HALF_UP)


def _sheet(wb: Workbook, title: str, header: list, rows: list[list], formats: dict[int, str] | None = None):
    ws = wb.create_sheet(title=title)
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append(row)
    for col_index, fmt in (formats or {}).items():
        for (cell,) in ws.iter_rows(min_row=2, min_col=col_index + 1, max_col=col_index + 1):
            if cell.value is not None:
                cell.number_format = fmt
    for column in ws.columns:
        width = max((len(str(c.value)) for c in column if c.value is not None), default=8)
        ws.column_dimensions[column[0].column_letter].width = min(60, max(8, width + 2))
    ws.freeze_panes = "A2"
    return ws


def _workbook_bytes(wb: Workbook) -> bytes:
    del wb[wb.sheetnames[0]]  # the empty default sheet openpyxl creates
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def render_department_xlsx(program, filters: DashboardFilters) -> bytes:
    c = department_export_context(program, filters)
    wb = Workbook()
    _sheet(
        wb,
        "About",
        ["Field", "Value"],
        [
            ["Program", f"{program.code} {program.name}"],
            ["Filters", filters.label],
            ["Attainment threshold", _num(c["threshold"])],
            ["Generated", c["generated_at"].strftime("%Y-%m-%d %H:%M")],
        ],
    )
    _sheet(
        wb,
        "PO summary",
        ["PO", "Outcome", "Average score", "Students with evidence", "Attainment rate"],
        [[f"PO {s.po.number}", s.po.short_name, _num(s.mean), s.n_evidence, s.rate] for s in c["summaries"]],
        {2: SCORE_FORMAT, 4: RATE_FORMAT},
    )
    attainment = c["attainment"]  # None when the program has no active PO set
    if attainment is not None:
        _sheet(
            wb,
            "Attainment",
            ["PO"] + [col.label for col in attainment.columns],
            [[f"PO {row.po.number}", *[cell.rate for cell in row.cells]] for row in attainment.rows],
            {i: RATE_FORMAT for i in range(1, len(attainment.columns) + 1)},
        )
    coverage = c["coverage"]
    _sheet(
        wb,
        "Coverage",
        ["Course"] + [f"PO {po.number}" for po in coverage.pos],
        [[row.course.code, *[cell.value for cell in row.cells]] for row in coverage.rows]
        + [["Total", *[t.value for t in coverage.totals]], ["Flags", *["; ".join(t.flags) for t in coverage.totals]]],
    )
    _sheet(
        wb,
        f"Completion {c['completion_term'].code}" if c["completion_term"] else "Completion",
        ["Course", "Section", "Students", "Assessments", "Published", "Mapping complete"],
        [
            [
                r.offering.course.code,
                r.offering.section,
                r.n_students,
                r.n_assessments,
                r.n_published,
                "yes" if r.mapping_complete else "no",
            ]
            for r in c["completion"]
        ],
    )
    return _workbook_bytes(wb)


# ---------- dispatcher used by the Celery task ----------


def render_export(job: ExportJob) -> tuple[bytes, str]:
    """Build the file for `job`. Returns (content, filename). Runs inside one snapshot."""
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    with repeatable_read_snapshot():
        if job.kind == ExportJob.Kind.COURSE:
            offering = job.offering
            content = render_course_pdf(offering) if job.fmt == ExportJob.Format.PDF else render_course_xlsx(offering)
            name = f"{slugify(offering.course.code)}-{offering.term.code}-{stamp}.{job.fmt}"
        elif job.kind == ExportJob.Kind.DEPARTMENT:
            filters = DashboardFilters.from_params(job.program, job.params)
            content = (
                render_department_pdf(job.program, filters)
                if job.fmt == ExportJob.Format.PDF
                else render_department_xlsx(job.program, filters)
            )
            name = f"{slugify(job.program.code)}-department-{stamp}.{job.fmt}"
        else:
            raise ValueError(f"Export kind {job.kind!r} is built by its own story (T2.4)")
    return content, name


def render_course_xlsx(offering) -> bytes:
    c = course_export_context(offering)
    summary = c["summary"]
    grid = c["grid"]
    wb = Workbook()
    _sheet(
        wb,
        "Course",
        ["Field", "Value"],
        [
            ["Course", f"{offering.course.code} {offering.course.title}"],
            ["Term", offering.term.name],
            ["Section", offering.section],
            ["Instructors", ", ".join(u.get_full_name() for u in c["instructors"])],
            ["Students", summary.enrolled],
            ["Mapping problems", len(c["lint"])],
            ["Generated", c["generated_at"].strftime("%Y-%m-%d %H:%M")],
        ],
    )
    _sheet(
        wb,
        "LO statistics",
        ["LO", "Description", "Class average", "Students with a score"],
        [[f"LO {s.number}", s.description, _num(s.mean), s.n] for s in summary.los],
        {2: SCORE_FORMAT},
    )
    _sheet(
        wb,
        "PO contribution",
        ["PO", "Outcome", "Course contribution score", "Students with a score"],
        [[f"PO {p.number}", p.short_name, _num(p.mean), p.n] for p in summary.po_contribution],
        {2: SCORE_FORMAT},
    )
    _sheet(
        wb,
        "Assessment-LO weights",
        ["Assessment"] + [f"LO {lo.number}" for lo in grid.los],
        [[a.name, *values] for a, values in c["a_lo_rows"]],
    )
    _sheet(
        wb,
        "LO-PO weights",
        ["LO"] + [f"PO {po.number}" for po in grid.pos],
        [[f"LO {lo.number}", *values] for lo, values in c["lo_po_rows"]],
    )
    _sheet(
        wb,
        "Mapping check",
        ["Code", "Severity", "Target", "Message"],
        [[i.code, i.severity, i.target, i.message] for i in c["lint"]],
    )
    return _workbook_bytes(wb)
