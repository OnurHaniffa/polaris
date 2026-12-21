"""What the assistant is allowed to see: course setup and mapping sums, never students or grades."""

from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.assistant.context import offering_context, program_context

STUDENT_DETAILS = ("Elif", "Yıldız", "2024-0041")


def test_offering_context_has_the_setup(elif_data):
    text = offering_context(elif_data.offering)
    assert "CSE 311 Software Engineering" in text
    assert "LO 1" in text and "LO 2" in text
    assert "Midterm" in text and "Project" in text
    assert "LO 2 → PO 2 (Problem solving): 5" in text


def test_offering_context_never_reads_students_or_grades(elif_data):
    with CaptureQueriesContext(connection) as queries:
        text = offering_context(elif_data.offering)
    for detail in STUDENT_DETAILS:
        assert detail not in text
    touched = " ".join(q["sql"] for q in queries.captured_queries)
    assert "grading_grade" not in touched
    assert "catalog_enrollment" not in touched
    assert "accounts_user" not in touched


def test_program_context_lists_coverage_and_flags(elif_data):
    text = program_context(elif_data.program)
    assert "CSE 311" in text
    assert "PO 1" in text and "PO 2" in text
    assert "Only 1 course" in text


def test_program_context_never_reads_students_or_grades(elif_data):
    with CaptureQueriesContext(connection) as queries:
        text = program_context(elif_data.program)
    for detail in STUDENT_DETAILS:
        assert detail not in text
    touched = " ".join(q["sql"] for q in queries.captured_queries)
    assert "grading_grade" not in touched
    assert "catalog_enrollment" not in touched
