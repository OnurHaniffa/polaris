import datetime as dt

import pytest

from apps.catalog.models import Term
from apps.core.tests.factories import (
    CourseFactory,
    LearningOutcomeFactory,
    LOPOWeightFactory,
    OfferingFactory,
    ProgramFactory,
    ProgramOutcomeFactory,
    ProgramOutcomeSetFactory,
    TermFactory,
)
from apps.scoring.aggregates import MIN_PO_COVERAGE, _level, coverage_matrix

pytestmark = pytest.mark.django_db


@pytest.fixture
def program():
    program = ProgramFactory(code="TST")
    po_set = ProgramOutcomeSetFactory(program=program, label="2023", effective_from_year=2020, is_active=True)
    for n in (1, 2, 3):
        ProgramOutcomeFactory(po_set=po_set, number=n, short_name=f"Outcome {n}", description=f"PO {n} text")
    return program


def _po(program, number):
    return program.po_sets.get(is_active=True).outcomes.get(number=number)


def _term(code, year, status=Term.Status.CLOSED):
    return TermFactory(code=code, name=code, starts_on=dt.date(year, 9, 15), ends_on=dt.date(year + 1, 1, 20), status=status)


def _link(offering, number, po, weight):
    lo = LearningOutcomeFactory(offering=offering, number=number, description=f"LO {number}")
    LOPOWeightFactory(learning_outcome=lo, program_outcome=po, weight=weight)
    return lo


def test_cells_sum_lo_weights_per_course_and_po(program):
    term = _term("2025F", 2025)
    a = OfferingFactory(course=CourseFactory(program=program, code="CSE 101"), term=term)
    b = OfferingFactory(course=CourseFactory(program=program, code="CSE 102"), term=term)
    _link(a, 1, _po(program, 1), 4)
    _link(a, 2, _po(program, 1), 3)
    _link(b, 1, _po(program, 2), 5)

    m = coverage_matrix(program, terms=[term])

    assert [r.course.code for r in m.rows] == ["CSE 101", "CSE 102"]
    assert [c.value for c in m.rows[0].cells] == [7, 0, 0]
    assert [c.value for c in m.rows[1].cells] == [0, 5, 0]
    assert [t.value for t in m.totals] == [7, 5, 0]
    assert m.max_cell == 7


def test_po_linked_by_no_course_is_flagged(program):  # T1.6 AC 2
    term = _term("2025F", 2025)
    off = OfferingFactory(course=CourseFactory(program=program, code="CSE 101"), term=term)
    _link(off, 1, _po(program, 1), 4)

    m = coverage_matrix(program, terms=[term])
    po3 = m.totals[2]

    assert po3.value == 0
    assert po3.flags == ("Not covered by any course",)
    assert po3 in m.flagged


def test_single_course_and_low_total_flags(program):
    term = _term("2025F", 2025)
    off = OfferingFactory(course=CourseFactory(program=program, code="CSE 101"), term=term)
    _link(off, 1, _po(program, 1), 2)

    flags = coverage_matrix(program, terms=[term]).totals[0].flags

    assert "Only 1 course" in flags
    assert f"Under-covered (total 2, below {MIN_PO_COVERAGE})" in flags


def test_well_covered_po_has_no_flags(program):
    term = _term("2025F", 2025)
    for code in ("CSE 101", "CSE 102"):
        off = OfferingFactory(course=CourseFactory(program=program, code=code), term=term)
        _link(off, 1, _po(program, 1), 3)

    assert coverage_matrix(program, terms=[term]).totals[0].flags == ()


def test_only_latest_offering_of_a_course_counts(program):
    old, new = _term("2024F", 2024), _term("2025F", 2025)
    course = CourseFactory(program=program, code="CSE 311")
    _link(OfferingFactory(course=course, term=old), 1, _po(program, 1), 5)
    _link(OfferingFactory(course=course, term=new), 1, _po(program, 1), 2)

    m = coverage_matrix(program, terms=[old, new])

    assert len(m.rows) == 1
    assert m.rows[0].offering.term == new
    assert m.totals[0].value == 2


def test_offerings_outside_the_terms_are_ignored(program):
    inside, outside = _term("2025F", 2025), _term("2023F", 2023)
    _link(OfferingFactory(course=CourseFactory(program=program, code="CSE 101"), term=outside), 1, _po(program, 1), 5)

    m = coverage_matrix(program, terms=[inside])

    assert m.rows == ()
    assert all(t.flags == ("Not covered by any course",) for t in m.totals)


@pytest.mark.parametrize(
    ("value", "max_cell", "level"), [(0, 10, 0), (1, 10, 1), (3, 10, 2), (5, 10, 2), (6, 10, 3), (10, 10, 4), (4, 0, 0)]
)
def test_colour_level(value, max_cell, level):
    assert _level(value, max_cell) == level


def test_query_count_does_not_grow_with_courses(program, django_assert_max_num_queries):
    term = _term("2025F", 2025)
    for i in range(12):
        off = OfferingFactory(course=CourseFactory(program=program, code=f"CSE {100 + i}"), term=term)
        _link(off, 1, _po(program, 1 + i % 3), 3)

    with django_assert_max_num_queries(5):
        coverage_matrix(program, terms=[term])
