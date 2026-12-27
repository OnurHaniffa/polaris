import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.catalog.models import OfferingAssistant
from apps.catalog.services import add_assistant, remove_assistant
from apps.core.models import AuditEvent
from apps.core.tests.factories import UserFactory
from apps.core.tests.scenarios import elif_scenario
from apps.grading.services import save_grade

pytestmark = pytest.mark.django_db


def test_add_and_remove_assistant_are_audited():
    scenario = elif_scenario()
    instructor = scenario.offering.instructors.first()
    assistant = UserFactory(email="ta@example.com")

    row = add_assistant(instructor, scenario.offering, "TA@example.com ")
    assert row.user == assistant
    remove_assistant(instructor, row)

    actions = set(AuditEvent.objects.filter(offering=scenario.offering).values_list("action", flat=True))
    assert {"offering.assistant_add", "offering.assistant_remove"} <= actions
    assert not OfferingAssistant.objects.filter(offering=scenario.offering).exists()


def test_enrolled_student_cannot_be_assistant_of_own_course():
    scenario = elif_scenario()

    with pytest.raises(ValidationError, match="enrolled in this course"):
        add_assistant(scenario.offering.instructors.first(), scenario.offering, scenario.student.email)


def test_unknown_email_is_rejected():
    scenario = elif_scenario()

    with pytest.raises(ValidationError, match="No POlaris account"):
        add_assistant(scenario.offering.instructors.first(), scenario.offering, "nobody@example.com")


def test_grade_service_rejects_an_unassigned_user():
    scenario = elif_scenario()
    enrollment = scenario.student.enrollments.get(offering=scenario.offering)

    with pytest.raises(PermissionDenied):
        save_grade(UserFactory(), scenario.midterm, enrollment, "50")


def test_instructor_can_manage_assistants_and_ta_cannot(client):
    scenario = elif_scenario()
    instructor = scenario.offering.instructors.first()
    assistant = UserFactory(email="assistant@example.com")
    url = reverse("catalog:offering_assistants", kwargs={"offering_id": scenario.offering.pk})

    client.force_login(instructor)
    assert client.post(url, {"email": assistant.email}).status_code == 302
    row = OfferingAssistant.objects.get(offering=scenario.offering, user=assistant)

    client.force_login(assistant)
    assert client.get(url).status_code == 404

    client.force_login(instructor)
    assert client.post(url, {"remove": row.pk}).status_code == 302
    assert not OfferingAssistant.objects.filter(pk=row.pk).exists()
