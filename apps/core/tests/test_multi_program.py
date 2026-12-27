import pytest
from django.urls import reverse

from apps.core.tests.factories import (
    CourseFactory,
    EnrollmentFactory,
    MembershipFactory,
    OfferingFactory,
    ProgramFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def two_programs():
    cse = ProgramFactory(code="CSE")
    bme = ProgramFactory(code="BME")
    cse_head = UserFactory()
    bme_head = UserFactory()
    both = UserFactory()
    MembershipFactory(user=cse_head, program=cse, role="head")
    MembershipFactory(user=bme_head, program=bme, role="head")
    MembershipFactory(user=both, program=cse, role="head")
    MembershipFactory(user=both, program=bme, role="head")
    student = UserFactory()
    MembershipFactory(user=student, program=bme, role="student", cohort_year=2024)
    offering = OfferingFactory(course=CourseFactory(program=bme, code="BME 201"))
    EnrollmentFactory(offering=offering, student=student)
    return cse, bme, cse_head, bme_head, both, student, offering


def test_foreign_student_is_hidden(client, two_programs):
    _, bme, cse_head, _, _, student, _ = two_programs
    client.force_login(cse_head)
    url = reverse("reports:department_student", kwargs={"user_id": student.pk})
    assert client.get(url).status_code == 404


def test_foreign_offering_is_hidden(client, two_programs):
    _, _, cse_head, _, _, _, offering = two_programs
    client.force_login(cse_head)
    assert client.get(reverse("grading:sheet", kwargs={"offering_id": offering.pk})).status_code == 404


def test_switch_revalidates_program(client, two_programs):
    cse, bme, cse_head, _, _, _, _ = two_programs
    client.force_login(cse_head)
    assert client.post(reverse("switch_program"), {"program": bme.pk}).status_code == 404


def test_switch_and_open_redirect_guard(client, two_programs):
    cse, _, _, _, both, _, _ = two_programs
    client.force_login(both)
    response = client.post(reverse("switch_program"), {"program": cse.pk, "next": "https://evil.example/"})
    assert response.url == "/"
