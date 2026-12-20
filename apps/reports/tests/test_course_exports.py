import io

import pytest
from django.urls import reverse
from openpyxl import load_workbook

from apps.core.tests.scenarios import elif_scenario
from apps.reports import exports
from apps.scoring.engine import display

pytestmark = pytest.mark.django_db


@pytest.fixture
def elif_data():
    return elif_scenario(published=True)


def test_pdf_html_and_results_page_show_the_same_numbers(client, elif_data):  # T1.7 AC 1
    offering = elif_data.offering
    client.force_login(elif_data.instructor)
    screen = client.get(reverse("reports:results", args=[offering.pk])).content.decode()
    printed = exports.render_course_html(offering)
    summary = exports.course_export_context(offering)["summary"]

    expected = [display(s.mean) for s in summary.los]
    expected += [display(p.mean) for p in summary.po_contribution if p.mean is not None]
    assert {"86.0", "82.9", "85.0"} <= set(expected)
    for value in expected:
        assert value in screen, f"{value} missing on screen"
        assert value in printed, f"{value} missing in PDF"


def test_course_workbook_cells_are_numbers(elif_data):  # T1.7 AC 2
    wb = load_workbook(io.BytesIO(exports.render_course_xlsx(elif_data.offering)))

    assert wb.sheetnames == [
        "Course",
        "LO statistics",
        "PO contribution",
        "Assessment-LO weights",
        "LO-PO weights",
        "Mapping check",
    ]
    stats = wb["LO statistics"]
    means = {stats.cell(row=r, column=1).value: stats.cell(row=r, column=3) for r in range(2, stats.max_row + 1)}
    assert means["LO 1"].data_type == "n" and means["LO 1"].value == pytest.approx(86.0)
    assert means["LO 2"].data_type == "n" and means["LO 2"].value == pytest.approx(82.9)
    assert means["LO 1"].number_format == "0.0"
    assert wb["PO contribution"].cell(row=2, column=3).data_type == "n"
