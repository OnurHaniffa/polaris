from decimal import Decimal

import pytest

from apps.accounts.models import ProgramMembership
from apps.core.tests.factories import (
    MembershipFactory,
    OfferingFactory,
    ProgramOutcomeFactory,
    ProgramOutcomeSetFactory,
    UserFactory,
)
from apps.ingestion.validation import (
    DraftALO,
    DraftAssessment,
    DraftCourse,
    DraftLO,
    DraftLOPO,
    Origin,
    ReviewDraft,
)


@pytest.fixture
def wizard(db):
    """An open-term offering with one instructor and an active 3-PO set."""
    offering = OfferingFactory()
    program = offering.course.program
    po_set = ProgramOutcomeSetFactory(program=program, is_active=True)
    pos = [ProgramOutcomeFactory(po_set=po_set, number=n, description=f"Outcome {n} text") for n in (1, 2, 3)]
    instructor = UserFactory()
    MembershipFactory(user=instructor, program=program, role=ProgramMembership.Role.INSTRUCTOR)
    offering.instructors.add(instructor)

    class W:
        pass

    w = W()
    w.offering, w.program, w.po_set, w.pos, w.instructor = offering, program, po_set, pos, instructor
    return w


def make_draft() -> ReviewDraft:
    """Two LOs, two assessments, the Elif-shaped grids, with every origin represented."""
    return ReviewDraft(
        course=DraftCourse(code="CSE 311", title="Software Engineering", credits=Decimal("3"), ects=Decimal("6")),
        los=[
            DraftLO("l1", 1, "Explain design choices", "Learn design choices…"),
            DraftLO("l2", 2, "Apply agile practices", "Learn agile-SD methodology…"),
        ],
        assessments=[
            DraftAssessment("a1", "Midterm I", "midterm", Decimal("100"), Decimal("40"), "Midterm 40%"),
            DraftAssessment("a2", "Project", "project", Decimal("100"), Decimal("60"), "Project 60%"),
        ],
        a_lo=[
            DraftALO("a1", "l1", Decimal("40"), Origin.DERIVED),
            DraftALO("a1", "l2", Decimal("40"), Origin.DERIVED),
            DraftALO("a2", "l2", Decimal("60"), Origin.DOCUMENT),
        ],
        lo_po=[
            DraftLOPO("l1", 1, 4, Origin.DOCUMENT),
            DraftLOPO("l1", 2, 2, Origin.AI_SUGGESTED, "Design trade-offs need analysis."),
            DraftLOPO("l2", 3, 5, Origin.AI_SUGGESTED, "Agile is a team practice."),
        ],
        course_po_levels={1: 5, 2: 3, 3: 5},
        warnings=["Course weights sum to 100%."],
    )


@pytest.fixture
def draft():
    return make_draft()
