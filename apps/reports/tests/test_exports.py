import io

import pytest
from openpyxl import load_workbook

from apps.core.tests.factories import ProgramFactory
from apps.reports import exports
from apps.reports.filters import DashboardFilters

pytestmark = pytest.mark.django_db


@pytest.fixture
def program():
    return ProgramFactory(code="TST")


def test_department_html_prints_filters_and_snapshot_note(program):
    filters = DashboardFilters.from_params(program, {"f": "1"})
    html = exports.render_department_html(program, filters)

    assert filters.label in html
    assert "one database snapshot" in html


def test_department_without_po_set_still_renders(program):
    """department_context() gives attainment=None here: neither the PDF nor the workbook may crash."""
    filters = DashboardFilters.from_params(program, {"f": "1"})

    assert "Attainment rate (share" not in exports.render_department_html(program, filters)
    wb = load_workbook(io.BytesIO(exports.render_department_xlsx(program, filters)))
    assert "Attainment" not in wb.sheetnames
    assert wb.sheetnames[:2] == ["About", "PO summary"]


def test_department_workbook_has_about_and_coverage(program):
    filters = DashboardFilters.from_params(program, {"f": "1"})
    wb = load_workbook(io.BytesIO(exports.render_department_xlsx(program, filters)))

    assert wb["About"].cell(row=3, column=2).value == filters.label
    assert "Coverage" in wb.sheetnames


def test_real_pdf_bytes():
    try:
        pdf = exports.html_to_pdf("<html><body><p>İğüşçö ok</p></body></html>")
    except (ImportError, OSError) as exc:  # WeasyPrint raises OSError when Pango is missing
        pytest.skip(f"WeasyPrint or its system libraries missing: {exc}")
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1000
