from decimal import Decimal

import pytest
from django.urls import reverse

from apps.core import audit
from apps.core.tests.factories import GradeFactory, MembershipFactory, UserFactory
from apps.core.tests.scenarios import elif_scenario
from apps.grading.services import publish_assessment, save_grade
from apps.reports.history import describe_events
from apps.reports.selectors import grade_history, history_events

pytestmark = pytest.mark.django_db


@pytest.fixture
def s():
    s = elif_scenario(published=False)
    s.teacher = UserFactory(first_name="Can", last_name="Aydın")
    s.offering.instructors.add(s.teacher)
    MembershipFactory(user=s.teacher, program=s.offering.course.program, role="instructor")
    s.enrollment = s.offering.enrollments.get(student=s.student)
    return s


def test_change_then_publish_shows_two_events_in_order(s, client):  # T1.4 AC 1
    grade = s.midterm.grades.get(enrollment=s.enrollment)
    grade.score = Decimal("75")
    grade.save()  # starting value: set directly, no audit event

    save_grade(s.teacher, s.midterm, s.enrollment, "78")
    publish_assessment(s.teacher, s.midterm)

    events = list(grade_history(s.teacher, s.midterm, s.enrollment))
    assert [e.action for e in events] == ["grade.update", "assessment.publish"]
    assert all(e.actor == s.teacher for e in events)

    row = describe_events(events)[0]
    assert row.subject == f"{s.student.get_full_name()} · {s.midterm.name}"
    score = next(c for c in row.changes if c.field == "score")
    assert Decimal(score.before) == 75 and Decimal(score.after) == 78

    client.force_login(s.teacher)
    url = reverse("grading:cell_history", args=[s.offering.pk, s.midterm.pk, s.enrollment.pk])
    html = client.get(url).content.decode()
    assert html.index("Grade changed") < html.index("Assessment published")
    assert "by Can Aydın" in html


def test_other_instructor_sees_nothing(s, client):  # T1.4 AC 2
    save_grade(s.teacher, s.midterm, s.enrollment, "70")
    stranger = UserFactory()
    MembershipFactory(user=stranger, program=s.offering.course.program, role="instructor")

    assert not history_events(stranger, offering=s.offering).exists()
    assert not grade_history(stranger, s.midterm, s.enrollment).exists()
    client.force_login(stranger)
    assert client.get(reverse("reports:history", args=[s.offering.pk])).status_code == 404


def test_kind_and_actor_filters(s):
    save_grade(s.teacher, s.midterm, s.enrollment, "70")
    publish_assessment(s.teacher, s.midterm)
    other = UserFactory()
    audit.record(other, "lo.update", s.lo1, before={"description": "a"}, after={"description": "b"}, offering=s.offering)

    grades = history_events(s.teacher, offering=s.offering, kind="grades")
    assert {e.action for e in grades} == {"grade.update"}
    publishes = history_events(s.teacher, offering=s.offering, kind="publish")
    assert {e.action for e in publishes} == {"assessment.publish"}
    by_other = history_events(s.teacher, offering=s.offering, actor=str(other.pk))
    assert [e.action for e in by_other] == ["lo.update"]


def test_big_diffs_are_summarised(s):
    before = {f"c{i}": "1" for i in range(10)}
    after = {f"c{i}": "2" for i in range(10)}
    audit.record(s.teacher, "lo_po.update", s.offering, before=before, after=after, offering=s.offering)

    row = describe_events(history_events(s.teacher, offering=s.offering))[0]
    assert row.label == "LO → PO weights saved"
    assert row.changes == ()
    assert row.summary == "10 values changed"


def test_department_history_for_head_only(s, client):
    save_grade(s.teacher, s.midterm, s.enrollment, "70")
    head = UserFactory()
    MembershipFactory(user=head, program=s.offering.course.program, role="head")

    client.force_login(head)
    page = client.get(reverse("reports:department_history")).content.decode()
    assert "Grade changed" in page
    assert s.offering.course.code in page

    client.force_login(s.teacher)
    assert client.get(reverse("reports:department_history")).status_code == 404


def test_htmx_filter_returns_timeline_only(s, client):
    save_grade(s.teacher, s.midterm, s.enrollment, "70")
    client.force_login(s.teacher)
    html = client.get(
        reverse("reports:history", args=[s.offering.pk]), {"kind": "publish"}, headers={"HX-Request": "true"}
    ).content.decode()

    assert html.lstrip().startswith('<div id="timeline">')
    assert "No changes recorded" in html


def test_page_query_count_is_constant(s, client, django_assert_max_num_queries):
    for i in range(60):
        enrollment_grade = GradeFactory(assessment=s.project, score=i)
        audit.record(
            s.teacher, "grade.update", enrollment_grade, before={"score": None}, after={"score": str(i)}, offering=s.offering
        )
    client.force_login(s.teacher)

    with django_assert_max_num_queries(19):
        response = client.get(reverse("reports:history", args=[s.offering.pk]))
    assert response.status_code == 200
