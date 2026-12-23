"""Course overview (redesign task 4): the numbered setup stepper, the syllabus card and the course facts."""

import re
from html.parser import HTMLParser

import pytest
from django.urls import reverse

from apps.core.tests.factories import (
    AssessmentFactory,
    CourseFactory,
    EnrollmentFactory,
    LearningOutcomeFactory,
    MembershipFactory,
    OfferingFactory,
    ProgramFactory,
    TermFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db

STEPS = ["Learning outcomes", "Assessments", "Assessment → LO weights", "LO → PO weights", "Students enrolled"]
# Queries the overview made before the redesign (measured on develop 8ed2bfa with this test's data: session,
# user, roles, offering, permissions, student count, setup status, instructors, navigation). The new page must
# not add any.
QUERY_BUDGET = 15


class _FirstList(HTMLParser):
    """The text of each <li> in the first <ol> of a fragment, whitespace collapsed (hidden text included)."""

    def __init__(self):
        super().__init__()
        self.depth, self.finished, self.items = 0, False, []

    def handle_starttag(self, tag, attrs):
        if self.finished:
            return
        if tag == "ol":
            self.depth += 1
        elif tag == "li" and self.depth == 1:
            self.items.append("")

    def handle_endtag(self, tag):
        if tag == "ol" and self.depth:
            self.depth -= 1
            self.finished = not self.depth

    def handle_data(self, data):
        if self.depth and self.items and not self.finished:
            self.items[-1] += data


def checklist_steps(html):
    start = html.index('id="checklist-title-')
    parser = _FirstList()
    parser.feed(html[start:])
    return [" ".join(item.split()) for item in parser.items]


@pytest.fixture
def program():
    return ProgramFactory(code="TST")


@pytest.fixture
def teacher(program):
    user = UserFactory(first_name="Can", last_name="Aydın")
    MembershipFactory(user=user, program=program, role="instructor")
    return user


def half_set_up(program, teacher, **term):
    """LOs and assessments exist; no weights; one student."""
    offering = OfferingFactory(course=CourseFactory(program=program, code="CSE 311"), term=TermFactory(**term))
    offering.instructors.add(teacher)
    LearningOutcomeFactory(offering=offering, number=1)
    AssessmentFactory(offering=offering, name="Midterm I", position=1)
    AssessmentFactory(offering=offering, name="Project", position=2)
    EnrollmentFactory(offering=offering)
    return offering


def overview(client, user, offering):
    client.force_login(user)
    response = client.get(reverse("catalog:offering", kwargs={"offering_id": offering.pk}))
    assert response.status_code == 200
    return response.content.decode()


def test_checklist_is_an_ordered_list_of_the_five_steps(client, program, teacher):
    html = overview(client, teacher, half_set_up(program, teacher))
    assert re.search(r"<h2[^>]*>\s*Setup checklist\s*</h2>", html)
    assert "{#" not in html and "#}" not in html  # a multi-line {# #} comment renders as text
    steps = checklist_steps(html)
    assert len(steps) == 5
    for step, name in zip(steps, STEPS, strict=True):
        assert name in step, (name, step)


def test_each_step_says_done_or_to_do_in_words(client, program, teacher):
    steps = checklist_steps(overview(client, teacher, half_set_up(program, teacher)))
    states = [re.search(r"\b(Done|To do):", step).group(1) for step in steps]
    assert states == ["Done", "Done", "To do", "To do", "Done"]


def test_done_steps_show_their_count_when_it_is_already_known(client, program, teacher):
    steps = checklist_steps(overview(client, teacher, half_set_up(program, teacher)))
    assert "2 added" in steps[1]  # assessments: status.assessment_count
    assert "1 enrolled" in steps[4]  # students: the overview's student_count


def test_syllabus_card_shows_when_the_setup_can_be_edited(client, program, teacher):
    offering = half_set_up(program, teacher)
    html = overview(client, teacher, offering)
    assert "Set up from the syllabus" in html
    assert reverse("ingestion:start", kwargs={"offering_id": offering.pk}) in html


def test_syllabus_card_is_hidden_in_a_closed_term(client, program, teacher):
    offering = half_set_up(program, teacher, code="2025F", name="Fall 2025", status="closed")
    html = overview(client, teacher, offering)
    assert "Set up from the syllabus" not in html
    assert reverse("ingestion:start", kwargs={"offering_id": offering.pk}) not in html
    assert "Term closed: read-only" in html


def test_course_facts_show_students_term_status_and_instructors(client, program, teacher):
    html = overview(client, teacher, half_set_up(program, teacher))
    assert re.search(r"<h2[^>]*>\s*Course facts\s*</h2>", html)
    facts = html[html.index("Course facts") :]
    assert "Can Aydın" in facts and "Open" in facts and "Term closed" not in html


def test_setup_page_shows_the_same_stepper(client, program, teacher):
    offering = half_set_up(program, teacher)
    client.force_login(teacher)
    html = client.get(reverse("outcomes:setup", kwargs={"offering_id": offering.pk})).content.decode()
    steps = checklist_steps(html)
    assert len(steps) == 5 and "Students enrolled" in steps[4]


def test_overview_adds_no_queries(client, program, teacher, django_assert_max_num_queries):
    offering = half_set_up(program, teacher)
    client.force_login(teacher)
    with django_assert_max_num_queries(QUERY_BUDGET):
        client.get(reverse("catalog:offering", kwargs={"offering_id": offering.pk}))
