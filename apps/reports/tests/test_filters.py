# apps/reports/tests/test_filters.py
import datetime as dt

import pytest
from django.http import QueryDict

from apps.catalog.models import Term
from apps.core.tests.factories import MembershipFactory, ProgramFactory, TermFactory
from apps.reports.filters import DashboardFilterForm, DashboardFilters

pytestmark = pytest.mark.django_db


@pytest.fixture
def terms():
    Term.objects.all().delete()   # the seed migration creates none, but be explicit
    def make(code, name, year, month, status):
        return TermFactory(code=code, name=name, starts_on=dt.date(year, month, 1),
                           ends_on=dt.date(year, month + 3, 28), status=status)
    return [
        make("2025F", "Fall 2025", 2025, 9, Term.Status.CLOSED),
        make("2026S", "Spring 2026", 2026, 2, Term.Status.CLOSED),
        make("2026F", "Fall 2026", 2026, 9, Term.Status.OPEN),
    ]


@pytest.fixture
def program():
    program = ProgramFactory(code="TST")
    for year in (2023, 2024):
        MembershipFactory(program=program, role="student", cohort_year=year)
    return program


def test_defaults_on_first_visit(terms, program):
    filters = DashboardFilterForm(QueryDict(""), program=program).filters()

    assert filters.term_from.code == "2025F"
    assert filters.term_to.code == "2026S"           # latest CLOSED term
    assert filters.closed_only is True
    assert filters.cohort is None
    assert [t.code for t in filters.terms] == ["2025F", "2026S"]


def test_unticked_closed_only_includes_open_terms(terms, program):
    qd = QueryDict("f=1&term_from=2025F&term_to=2026F&cohort=")
    filters = DashboardFilterForm(qd, program=program).filters()

    assert filters.closed_only is False
    assert [t.code for t in filters.terms] == ["2025F", "2026S", "2026F"]


def test_reversed_range_is_swapped(terms, program):
    qd = QueryDict("f=1&term_from=2026S&term_to=2025F&closed_only=1")
    filters = DashboardFilterForm(qd, program=program).filters()

    assert (filters.term_from.code, filters.term_to.code) == ("2025F", "2026S")


def test_unknown_term_falls_back_to_defaults(terms, program):
    qd = QueryDict("f=1&term_from=1999F&term_to=2026F")
    filters = DashboardFilterForm(qd, program=program).filters()

    assert filters.term_to.code == "2026S"
    assert filters.closed_only is True


def test_cohort_choices_and_parsing(terms, program):
    form = DashboardFilterForm(QueryDict("f=1&cohort=2024&closed_only=1"), program=program)

    assert [c[0] for c in form.fields["cohort"].choices] == ["", "2023", "2024"]
    assert form.filters().cohort == 2024


def test_params_round_trip(terms, program):
    original = DashboardFilterForm(QueryDict("f=1&term_from=2025F&term_to=2026F&cohort=2023"),
                                   program=program).filters()
    again = DashboardFilters.from_params(program, original.to_params())

    assert again == original
    assert "including open terms" in original.label