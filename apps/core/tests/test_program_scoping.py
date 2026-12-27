"""Head pages work on a program where the user is head, and follow the program switcher
(follow-up review of #70, S9-07). Plus junk-input and sidebar fixes from the same review."""

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import translation

from apps.catalog.models import Course, OfferingAssistant, Program
from apps.core.templatetags.polaris import po_short, score
from apps.core.tests.factories import (
    CourseFactory,
    MembershipFactory,
    OfferingFactory,
    ProgramFactory,
    ProgramOutcomeFactory,
    ProgramOutcomeSetFactory,
    UserFactory,
)
from apps.core.tests.scenarios import elif_scenario
from apps.reports.models import ExportJob

pytestmark = pytest.mark.django_db


def _program_with_po(code):
    program = Program.objects.filter(code=code).first() or ProgramFactory(code=code)
    po_set = program.po_sets.filter(is_active=True).first() or ProgramOutcomeSetFactory(
        program=program, is_active=True, effective_from_year=2020
    )
    po = po_set.outcomes.first() or ProgramOutcomeFactory(po_set=po_set, number=1)
    CourseFactory(program=program, code=f"{code} 999", title=f"{code} only course")
    return program, po


def test_head_pages_ignore_a_program_where_the_user_is_only_an_instructor(client):
    cse, _ = _program_with_po("CSE")
    bme, _ = _program_with_po("BME")  # sorts before CSE, so it is the default active program
    head = UserFactory()
    MembershipFactory(user=head, program=cse, role="head")
    MembershipFactory(user=head, program=bme, role="instructor")
    client.force_login(head)

    page = client.get(reverse("catalog:courses"))
    assert "CSE 999" in page.content.decode()
    assert "BME 999" not in page.content.decode()
    client.post(reverse("catalog:courses"), {"code": "XYZ 101", "title": "New", "credits": "3", "ects": "6"})
    assert Course.objects.get(code="XYZ 101").program == cse
    dashboard = client.get(reverse("reports:department"))
    assert dashboard.status_code == 200
    assert dashboard.context["program"] == cse


def test_switching_to_a_program_where_the_user_is_a_student_gives_no_head_powers(client):
    cse, _ = _program_with_po("CSE")
    zzz, zzz_po = _program_with_po("ZZZ")
    head = UserFactory()
    MembershipFactory(user=head, program=cse, role="head")
    MembershipFactory(user=head, program=zzz, role="student", cohort_year=2024)
    client.force_login(head)
    client.post(reverse("switch_program"), {"program": zzz.pk})
    assert "ZZZ 999" not in client.get(reverse("catalog:courses")).content.decode()
    assert client.get(reverse("catalog:po_edit", args=[zzz_po.pk])).status_code == 404


def test_drilldown_and_export_follow_the_program_switch(client):
    cse, cse_po = _program_with_po("CSE")
    bme, _ = _program_with_po("BME")
    head = UserFactory()
    MembershipFactory(user=head, program=cse, role="head")
    MembershipFactory(user=head, program=bme, role="head")
    client.force_login(head)
    client.post(reverse("switch_program"), {"program": cse.pk})

    assert client.get(reverse("reports:department")).context["program"] == cse
    drill = client.get(reverse("reports:attainment_students", args=[cse_po.pk]), {"by": "cohort", "key": "2024"})
    assert drill.status_code == 200
    client.post(reverse("reports:department_export", args=["xlsx"]), {"f": "1"})
    assert ExportJob.objects.filter(kind=ExportJob.Kind.DEPARTMENT).latest("pk").program == cse
    assert client.get(reverse("reports:department_history")).status_code == 200


def test_switch_program_with_a_non_numeric_id_is_a_404():
    client = Client(raise_request_exception=False)
    client.force_login(UserFactory(is_superuser=True))
    assert client.post(reverse("switch_program"), {"program": "abc"}).status_code == 404


def test_removing_an_assistant_with_a_non_numeric_id_is_a_404():
    scenario = elif_scenario(published=False)
    client = Client(raise_request_exception=False)
    client.force_login(scenario.offering.instructors.first())
    url = reverse("catalog:offering_assistants", kwargs={"offering_id": scenario.offering.pk})
    assert client.post(url, {"remove": "abc"}).status_code == 404


def _nav_labels(response):
    return [str(item["label"]) for item in response.context["nav_items"]]


def test_courses_i_assist_is_only_in_the_sidebar_of_assistants(client):
    cse, _ = _program_with_po("CSE")
    head = UserFactory()
    MembershipFactory(user=head, program=cse, role="head")
    client.force_login(head)
    assert "Courses I assist" not in _nav_labels(client.get(reverse("reports:department")))

    assistant = UserFactory()
    OfferingAssistant.objects.create(offering=OfferingFactory(), user=assistant, added_by=UserFactory())
    client.force_login(assistant)
    assert "Courses I assist" in _nav_labels(client.get(reverse("catalog:assisting")))


def test_language_filters_work_with_no_active_language():
    po = ProgramOutcomeFactory(short_name="Teamwork")
    with translation.override(None):
        assert po_short(po) == "Teamwork"
        assert score(85) == "85.0"
