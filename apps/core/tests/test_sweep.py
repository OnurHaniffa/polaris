"""The sweep of the remaining pages into the new frame (redesign Task 7): breadcrumbs in the app bar, a page head
first in <main> on every list and course page, the login page's first impression, and the small template fixes."""

import re

import pytest
from django.urls import reverse

from apps.core.tests.factories import (
    CourseFactory,
    MembershipFactory,
    OfferingFactory,
    ProgramFactory,
    ProgramOutcomeFactory,
    ProgramOutcomeSetFactory,
    TermFactory,
    UserFactory,
)
from apps.core.tests.scenarios import one_lo_class

pytestmark = pytest.mark.django_db

PAGEHEAD_FIRST = re.compile(r"<main\b[^>]*>\s*<[^>]*\bpl-pagehead\b")


def appbar(html):
    match = re.search(r'<header class="pl-appbar.*?</header>', html, re.S)
    assert match, "no app bar"
    return match.group(0)


@pytest.fixture
def course():
    """An offering taught by an instructor who is also the program's head (the demo's Deniz Kara)."""
    program = ProgramFactory()
    instructor = UserFactory()
    MembershipFactory(user=instructor, program=program, role="instructor")
    offering = OfferingFactory(course=CourseFactory(program=program, code="CSE 311"), instructors=[instructor])
    return offering, instructor


# ---------- login ----------


def test_login_page_has_brand_description_and_panel(client):
    html = client.get(reverse("accounts:login")).content.decode()
    assert 'class="pl-login' in html
    assert re.search(r'class="pl-brand[^"]*"[^>]*>\s*<svg', html), "brand star before the name"
    assert "pl-login__lead" in html  # one line on what POlaris is
    assert re.search(r'class="pl-panel[^"]*"', html), "the form sits in a white panel"
    # what the e2e login and screen readers rely on
    assert ">University email</label>" in html
    assert ">Password</label>" in html
    assert re.search(r"<button[^>]*>\s*Log in\s*</button>", html)


# ---------- course pages: breadcrumbs and the course header ----------


@pytest.mark.parametrize(
    ("url_name", "crumb"),
    [
        ("catalog:offering", None),
        ("outcomes:setup", "Setup"),
        ("outcomes:mapping", "Mapping"),
        ("grading:sheet", "Grades"),
        ("reports:results", "Results"),
        ("reports:history", "History"),
        ("grading:upload", "Grades"),
    ],
)
def test_course_pages_show_breadcrumbs_in_the_app_bar(client, course, url_name, crumb):
    offering, instructor = course
    client.force_login(instructor)
    html = client.get(reverse(url_name, kwargs={"offering_id": offering.pk})).content.decode()
    bar = appbar(html)
    assert f'href="{reverse("catalog:teaching")}"' in bar and "My courses" in bar
    assert "CSE 311" in bar
    if crumb:
        assert re.search(rf'aria-current="page"[^>]*>\s*{crumb}\s*<', bar)


def test_head_reaches_course_from_offerings_crumb(client, course):
    offering, _ = course
    head = UserFactory()
    MembershipFactory(user=head, program=offering.course.program, role="head")
    client.force_login(head)
    bar = appbar(client.get(reverse("outcomes:setup", kwargs={"offering_id": offering.pk})).content.decode())
    assert f'href="{reverse("catalog:offerings")}"' in bar


@pytest.mark.parametrize("url_name", ["reports:results", "reports:history"])
def test_results_and_history_open_with_the_course_header(client, course, url_name):
    offering, instructor = course
    client.force_login(instructor)
    html = client.get(reverse(url_name, kwargs={"offering_id": offering.pk})).content.decode()
    assert PAGEHEAD_FIRST.search(html)
    assert 'class="pl-tabs"' in html
    assert re.search(r'<a href="[^"]+" class="active" aria-current="page">', html)


def test_histogram_bars_get_percentage_heights(client):
    data = one_lo_class(students_scores=[(None, 95), (None, 55)])
    instructor = UserFactory()
    MembershipFactory(user=instructor, program=data.program, role="instructor")
    data.offering.instructors.add(instructor)
    client.force_login(instructor)
    html = client.get(reverse("reports:results", args=[data.offering.pk])).content.decode()
    assert 'style="height: 100%"' in html
    assert "{ h }}" not in html


# ---------- department and list pages ----------


@pytest.fixture
def head(client):
    program = ProgramFactory()
    user = UserFactory()
    MembershipFactory(user=user, program=program, role="head")
    client.force_login(user)
    return user, program


@pytest.mark.parametrize(
    ("url_name", "crumb"),
    [
        ("catalog:terms", "Terms"),
        ("catalog:courses", "Courses"),
        ("catalog:offerings", "Offerings"),
        ("catalog:outcomes", "Program outcomes"),
        ("reports:department_history", "History"),
        ("catalog:enrollment_import", "Import a class list"),
    ],
)
def test_department_pages_have_page_head_and_breadcrumbs(client, head, url_name, crumb):
    html = client.get(reverse(url_name)).content.decode()
    assert PAGEHEAD_FIRST.search(html), "page head must be the first element in <main>"
    bar = appbar(html)
    assert "Department" in bar
    assert re.search(rf'aria-current="page"[^>]*>\s*{crumb}\s*<', bar)


def test_enrollments_page_has_page_head(client, head):
    _, program = head
    offering = OfferingFactory(course=CourseFactory(program=program, code="CSE 311"))
    html = client.get(reverse("catalog:enrollments", kwargs={"offering_id": offering.pk})).content.decode()
    assert PAGEHEAD_FIRST.search(html)
    assert "CSE 311" in appbar(html)


def test_attainment_students_is_a_full_page(client, head):
    _, program = head
    po = ProgramOutcomeFactory(po_set=ProgramOutcomeSetFactory(program=program, is_active=True), number=3)
    TermFactory()
    html = client.get(reverse("reports:attainment_students", args=[po.pk]) + "?by=cohort&key=2024").content.decode()
    assert "pl-sidebar" in html  # the app frame, not a bare fragment
    assert PAGEHEAD_FIRST.search(html)
    assert "PO 3" in html


def test_teaching_page_has_page_head(client, course):
    _, instructor = course
    client.force_login(instructor)
    html = client.get(reverse("catalog:teaching")).content.decode()
    assert PAGEHEAD_FIRST.search(html)
    assert "My courses" in html


# ---------- sidebar ----------


def test_only_the_closest_nav_item_is_active():
    """/department/terms/ starts with /department/ too; only Terms is the current page, not Overview as well."""
    from apps.core.navigation import nav_items_for

    def active(path):
        return [item["label"] for item in nav_items_for("head", path) if item["active"]]

    assert active(reverse("catalog:terms")) == ["Terms"]
    assert active(reverse("catalog:term_edit", args=[1])) == ["Terms"]
    assert active(reverse("reports:department")) == ["Overview"]
    assert active(reverse("reports:department_history")) == ["Overview"]  # no item of its own: the closest one


# ---------- setup checklist: no "Open →" buttons when the course can't be edited ----------


@pytest.mark.parametrize(("status", "buttons"), [("open", True), ("closed", False)])
def test_setup_checklist_open_buttons_only_when_editable(client, status, buttons):
    program = ProgramFactory()
    instructor = UserFactory()
    MembershipFactory(user=instructor, program=program, role="instructor")
    term = TermFactory(status=status)
    offering = OfferingFactory(course=CourseFactory(program=program), term=term, instructors=[instructor])
    client.force_login(instructor)
    html = client.get(reverse("catalog:offering", kwargs={"offering_id": offering.pk})).content.decode()
    assert "Setup checklist" in html
    assert ("pl-step__go" in html) is buttons
