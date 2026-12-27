import pytest
from django.urls import reverse

from apps.catalog.models import OfferingAssistant
from apps.core.tests.factories import OfferingFactory, UserFactory
from apps.core.tests.scenarios import elif_scenario
from apps.grading.models import Grade

pytestmark = pytest.mark.django_db


@pytest.fixture
def assistant_client(client):
    scenario = elif_scenario(published=False)
    assistant = UserFactory()
    OfferingAssistant.objects.create(
        offering=scenario.offering,
        user=assistant,
        added_by=scenario.offering.instructors.first(),
    )
    client.force_login(assistant)
    return client, scenario


@pytest.mark.parametrize(
    ("name", "extra", "expected"),
    [
        ("grading:sheet", {}, 200),
        ("catalog:offering", {}, 404),
        ("outcomes:setup", {}, 404),
        ("outcomes:mapping", {}, 404),
        ("reports:results", {}, 404),
        ("reports:history", {}, 404),
        ("grading:upload", {}, 404),
        ("catalog:offering_assistants", {}, 404),
    ],
)
def test_assistant_access_is_limited_to_grade_sheet(assistant_client, name, extra, expected):
    client, scenario = assistant_client
    url = reverse(name, kwargs={"offering_id": scenario.offering.pk, **extra})

    assert client.get(url).status_code == expected


def test_assistant_can_save_draft_but_not_publish(assistant_client):
    client, scenario = assistant_client
    enrollment = scenario.student.enrollments.get(offering=scenario.offering)
    cell = reverse(
        "grading:cell",
        kwargs={
            "offering_id": scenario.offering.pk,
            "assessment_id": scenario.midterm.pk,
            "enrollment_id": enrollment.pk,
        },
    )

    assert client.post(cell, {"value": "77"}, headers={"HX-Request": "true"}).status_code == 200
    grade = Grade.objects.get(assessment=scenario.midterm, enrollment=enrollment)
    assert str(grade.score) == "77.00"
    assert grade.published_score is None

    publish = reverse(
        "grading:publish",
        kwargs={"offering_id": scenario.offering.pk, "assessment_id": scenario.midterm.pk},
    )
    assert client.post(publish).status_code == 404


def test_assistant_sees_only_assigned_courses(assistant_client):
    client, scenario = assistant_client
    other = OfferingFactory()

    assert client.get(reverse("grading:sheet", kwargs={"offering_id": other.pk})).status_code == 404
    assisting = client.get(reverse("catalog:assisting"))
    assert assisting.status_code == 200
    assert scenario.offering.course.code in assisting.content.decode()
    assert other.course.code not in assisting.content.decode()


def test_assistant_is_read_only_after_term_closes(assistant_client):
    client, scenario = assistant_client
    scenario.offering.term.status = "closed"
    scenario.offering.term.save(update_fields=["status"])
    enrollment = scenario.student.enrollments.get(offering=scenario.offering)
    cell = reverse(
        "grading:cell",
        kwargs={
            "offering_id": scenario.offering.pk,
            "assessment_id": scenario.midterm.pk,
            "enrollment_id": enrollment.pk,
        },
    )

    assert client.get(reverse("grading:sheet", kwargs={"offering_id": scenario.offering.pk})).status_code == 200
    assert client.post(cell, {"value": "77"}, headers={"HX-Request": "true"}).status_code == 404
