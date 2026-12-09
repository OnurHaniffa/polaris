"""The offering every upload test uses. It matches seed/grades/*.csv exactly."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.catalog.models import Term
from apps.core.tests.factories import (
    AssessmentFactory,
    EnrollmentFactory,
    GradeFactory,
    MembershipFactory,
    OfferingFactory,
    UserFactory,
)

STUDENTS = [("Elif", "Yıldız"), ("Ahmet", "Kaya"), ("Zeynep", "Arslan"), ("Mert", "Çelik"), ("Selin", "Koç"), ("Burak", "Öztürk")]


@pytest.fixture
def upload_course(db):
    offering = OfferingFactory(term__status=Term.Status.OPEN)
    instructor = UserFactory(email="instructor@example.com")
    MembershipFactory(user=instructor, program=offering.course.program, role="instructor")
    offering.instructors.add(instructor)
    midterm = AssessmentFactory(offering=offering, name="Midterm I", kind="midterm", max_score=Decimal("100"), position=1)
    project = AssessmentFactory(offering=offering, name="Project", kind="project", max_score=Decimal("100"), position=2)
    quiz = AssessmentFactory(offering=offering, name="Quiz 1", kind="quiz", max_score=Decimal("20"), position=3)
    enrollments = {}
    for number, (first, last) in enumerate(STUDENTS, start=1):
        student = UserFactory(first_name=first, last_name=last, student_number=f"2026-{number:04d}")
        enrollments[student.student_number] = EnrollmentFactory(offering=offering, student=student)
    return SimpleNamespace(
        offering=offering, instructor=instructor, midterm=midterm, project=project, quiz=quiz, enrollments=enrollments
    )


@pytest.fixture
def messy_existing(upload_course):
    """Draft grades that exist before messy.csv is uploaded (to exercise update / unchanged)."""
    c = upload_course
    GradeFactory(assessment=c.midterm, enrollment=c.enrollments["2026-0001"], score=Decimal("90"))
    GradeFactory(assessment=c.project, enrollment=c.enrollments["2026-0001"], score=Decimal("75"))
    GradeFactory(assessment=c.quiz, enrollment=c.enrollments["2026-0002"], score=Decimal("15"))
    return c
