import datetime as dt

import pytest
from django.urls import reverse

from apps.catalog.models import Term
from apps.core.tests.factories import (
    MembershipFactory,
    ProgramFactory,
    ProgramOutcomeFactory,
    ProgramOutcomeSetFactory,
    TermFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def head_client(client):
    program = ProgramFactory(code="TST")
    po_set = ProgramOutcomeSetFactory(program=program, label="2023", effective_from_year=2020, is_active=True)
    ProgramOutcomeFactory(po_set=po_set, number=1, short_name="Maths", description="x")
    TermFactory(
        code="2025F",
        name="Fall 2025",
        starts_on=dt.date(2025, 9, 15),
        ends_on=dt.date(2026, 1, 20),
        status=Term.Status.CLOSED,
    )
    TermFactory(
        code="2026F",
        name="Fall 2026",
        starts_on=dt.date(2026, 9, 14),
        ends_on=dt.date(2027, 1, 22),
        status=Term.Status.OPEN,
    )
    head = UserFactory()
    MembershipFactory(user=head, program=program, role="head")
    client.force_login(head)
    return client


def test_full_page_shows_filters_and_default_label(head_client):
    html = head_client.get(reverse("reports:department")).content.decode()

    assert 'aria-label="Dashboard filters"' in html
    assert "Showing Fall 2025 · all cohorts · closed terms only." in html
    assert "Fall 2026 completion:" in html


def test_htmx_request_returns_only_the_body(head_client):
    response = head_client.get(
        reverse("reports:department"),
        {"f": "1", "term_from": "2025F", "term_to": "2026F"},
        headers={"HX-Request": "true"},
    )
    html = response.content.decode()

    assert html.lstrip().startswith('<div id="dashboard-body">')
    assert "<html" not in html
    assert "including open terms" in html


def test_student_cannot_open_dashboard(client):
    student = UserFactory()
    MembershipFactory(user=student, role="student", cohort_year=2024)
    client.force_login(student)

    assert client.get(reverse("reports:department")).status_code == 404
