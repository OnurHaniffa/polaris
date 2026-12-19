import datetime as dt

import pytest
from django.urls import reverse

from apps.catalog.models import Term
from apps.core.tests.factories import (
    CourseFactory,
    LearningOutcomeFactory,
    LOPOWeightFactory,
    MembershipFactory,
    OfferingFactory,
    ProgramFactory,
    ProgramOutcomeFactory,
    ProgramOutcomeSetFactory,
    TermFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


def test_dashboard_shows_uncovered_po_flag(client):
    program = ProgramFactory(code="TST")
    po_set = ProgramOutcomeSetFactory(program=program, label="2023", effective_from_year=2020, is_active=True)
    po1 = ProgramOutcomeFactory(po_set=po_set, number=1, short_name="Maths", description="x")
    ProgramOutcomeFactory(po_set=po_set, number=2, short_name="Ethics", description="y")
    term = TermFactory(
        code="2025F", name="Fall 2025", starts_on=dt.date(2025, 9, 15), ends_on=dt.date(2026, 1, 20), status=Term.Status.CLOSED
    )
    off = OfferingFactory(course=CourseFactory(program=program, code="CSE 101"), term=term)
    lo = LearningOutcomeFactory(offering=off, number=1, description="LO")
    LOPOWeightFactory(learning_outcome=lo, program_outcome=po1, weight=4)
    head = UserFactory()
    MembershipFactory(user=head, program=program, role="head")
    client.force_login(head)

    response = client.get(reverse("reports:department"))

    assert response.status_code == 200
    html = response.content.decode()
    assert "Coverage heat map" in html
    assert "PO 2</strong> Ethics: Not covered by any course" in html
