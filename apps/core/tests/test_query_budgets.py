# apps/core/tests/test_query_budgets.py
"""N+1 guard for the heavy pages (S7-07). Budgets = measured + ~20 %. If a test fails,
look for a loop that queries per row before raising the number."""

from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEvent
from apps.core.tests.factories import (
    EnrollmentFactory,
    GradeFactory,
    MembershipFactory,
    UserFactory,
)
from apps.core.tests.scenarios import elif_scenario
from apps.grading.models import Grade

pytestmark = pytest.mark.django_db


@pytest.fixture
def class_of_40():
    s = elif_scenario(published=True)
    program = s.offering.course.program
    now = timezone.now()
    for i in range(39):
        student = UserFactory()
        MembershipFactory(user=student, program=program, role="student", cohort_year=2024)
        enrollment = EnrollmentFactory(offering=s.offering, student=student)
        for assessment in (s.midterm, s.project):
            value = Decimal(50 + i)
            GradeFactory(assessment=assessment, enrollment=enrollment, score=value, published_score=value, published_at=now)
    s.teacher = UserFactory()
    s.offering.instructors.add(s.teacher)
    MembershipFactory(user=s.teacher, program=program, role="instructor")
    s.head = UserFactory()
    MembershipFactory(user=s.head, program=program, role="head")
    return s


@pytest.mark.parametrize(
    ("url_name", "who", "budget"),
    [
        ("grading:sheet", "teacher", 12),
        ("outcomes:mapping", "teacher", 15),
        ("reports:results", "teacher", 20),
        ("reports:history", "teacher", 15),
    ],
)
def test_offering_pages(client, class_of_40, django_assert_max_num_queries, url_name, who, budget):
    client.force_login(getattr(class_of_40, who))
    url = reverse(url_name, args=[class_of_40.offering.pk])
    with django_assert_max_num_queries(budget):
        assert client.get(url).status_code == 200


def test_student_profile(client, class_of_40, django_assert_max_num_queries):
    client.force_login(class_of_40.student)
    with django_assert_max_num_queries(35):
        assert client.get(reverse("student:profile")).status_code == 200


def test_department_dashboard(client, class_of_40, django_assert_max_num_queries):
    client.force_login(class_of_40.head)
    with django_assert_max_num_queries(40):
        assert client.get(reverse("reports:department")).status_code == 200


def test_grade_sheet_does_not_grow_with_class_size(client, class_of_40, django_assert_num_queries):
    """The real N+1 check: the same number of queries for 40 and for 41 students."""
    client.force_login(class_of_40.teacher)
    url = reverse("grading:sheet", args=[class_of_40.offering.pk])
    # Warm up first, so one-off queries of the first request are not counted.
    assert client.get(url).status_code == 200

    with CaptureQueriesContext(connection) as before:
        assert client.get(url).status_code == 200
    EnrollmentFactory(offering=class_of_40.offering)
    with django_assert_num_queries(len(before.captured_queries)):
        assert client.get(url).status_code == 200


def _add_grade_events(s, grades):
    for grade in grades:
        AuditEvent.objects.create(
            actor=s.teacher,
            action="grade.update",
            entity_type="grade",
            entity_id=grade.pk,
            offering=s.offering,
            before={"score": "50"},
            after={"score": "60"},
        )


def test_history_does_not_grow_with_event_count(client, class_of_40, django_assert_num_queries):
    s = class_of_40
    grades = list(Grade.objects.filter(assessment=s.midterm))
    _add_grade_events(s, grades[:5])
    client.force_login(s.teacher)
    url = reverse("reports:history", args=[s.offering.pk])
    assert client.get(url).status_code == 200  # warm up

    with CaptureQueriesContext(connection) as before:
        assert client.get(url).status_code == 200
    _add_grade_events(s, grades[5:30])
    with django_assert_num_queries(len(before.captured_queries)):
        assert client.get(url).status_code == 200


def _add_grade_events(s, grades):
    for grade in grades:
        AuditEvent.objects.create(
            actor=s.teacher,
            action="grade.update",
            entity_type="grade",
            entity_id=grade.pk,
            offering=s.offering,
            before={"score": "50"},
            after={"score": "60"},
        )


def test_history_does_not_grow_with_event_count(client, class_of_40, django_assert_num_queries):
    s = class_of_40
    grades = list(Grade.objects.filter(assessment=s.midterm))
    _add_grade_events(s, grades[:5])
    client.force_login(s.teacher)
    url = reverse("reports:history", args=[s.offering.pk])
    assert client.get(url).status_code == 200  # warm up

    with CaptureQueriesContext(connection) as before:
        assert client.get(url).status_code == 200
    _add_grade_events(s, grades[5:30])
    with django_assert_num_queries(len(before.captured_queries)):
        assert client.get(url).status_code == 200
