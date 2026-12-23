"""The four summary numbers at the top of the department overview (redesign Task 2).

Pure: built from the data department_context() already loads, so no new queries."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.catalog.models import Term
from apps.core.tests.factories import MembershipFactory, TermFactory, UserFactory
from apps.core.tests.scenarios import one_lo_class
from apps.reports.selectors import CompletionRow, department_kpis
from apps.scoring.aggregates import CoverageMatrix, CoverageTotal, POSummary

THRESHOLD = Decimal("60")


def po(number):
    return SimpleNamespace(number=number, short_name=f"PO{number}")


def summary(p, mean, n_evidence=0, n_attaining=0):
    return POSummary(po=p, mean=None if mean is None else Decimal(str(mean)), n_evidence=n_evidence, n_attaining=n_attaining)


def coverage(*flagged_pos, ok_pos=()):
    totals = [CoverageTotal(po=p, value=3, course_count=1, flags=("Only 1 course",)) for p in flagged_pos]
    totals += [CoverageTotal(po=p, value=9, course_count=3, flags=()) for p in ok_pos]
    totals.sort(key=lambda t: t.po.number)
    return CoverageMatrix(pos=tuple(t.po for t in totals), rows=(), totals=tuple(totals), max_cell=0)


def completion(*published_of):
    return [
        CompletionRow(
            offering=SimpleNamespace(course=SimpleNamespace(code=f"CSE {100 + i}")),
            n_students=10,
            n_assessments=total,
            n_published=published,
            has_los=True,
            has_assessment_lo=True,
            has_lo_po=True,
        )
        for i, (published, total) in enumerate(published_of)
    ]


def test_average_ignores_pos_without_evidence():
    summaries = [summary(po(1), 71.6, 120, 104), summary(po(2), 71.3, 120, 104), summary(po(3), None)]

    kpis = department_kpis(summaries, coverage(), [], THRESHOLD)

    assert kpis.avg_score == Decimal("71.5")  # 71.45 rounds half up, as everywhere else in POlaris
    assert kpis.n_pos_scored == 2


def test_rate_is_attaining_over_evidence():
    summaries = [summary(po(1), 71.6, 120, 104), summary(po(2), 71.5, 80, 71)]

    kpis = department_kpis(summaries, coverage(), [], THRESHOLD)

    assert kpis.rate == Decimal("87.5")
    assert kpis.attaining == 175
    assert kpis.with_evidence == 200


def test_attention_is_flagged_or_below_threshold_once():
    po3, po8, po9 = po(3), po(8), po(9)
    summaries = [summary(po(1), 80, 10, 9), summary(po3, 55, 10, 3), summary(po8, 70, 10, 8), summary(po9, 50, 10, 2)]

    kpis = department_kpis(summaries, coverage(po9, po8, ok_pos=(po(1), po3)), [], THRESHOLD)

    assert [p.number for p in kpis.attention] == [3, 8, 9]


def test_no_data_gives_none_not_crash():
    kpis = department_kpis([], coverage(), [], THRESHOLD)

    assert kpis.avg_score is None
    assert kpis.rate is None
    assert kpis.n_pos_scored == 0
    assert kpis.attention == ()
    assert (kpis.published, kpis.courses) == (0, 0)
    assert kpis.closest is None


def test_published_counts_courses_and_names_the_closest_one():
    rows = completion((3, 3), (1, 4), (2, 3), (0, 0))

    kpis = department_kpis([], coverage(), rows, THRESHOLD)

    assert (kpis.published, kpis.courses) == (1, 4)
    assert kpis.closest is rows[2]  # 2 of 3 beats 1 of 4; the fully published course does not count


def test_no_closest_course_when_nothing_is_published_yet():
    kpis = department_kpis([], coverage(), completion((0, 3), (0, 2)), THRESHOLD)

    assert kpis.closest is None


@pytest.mark.django_db
def test_department_page_shows_kpis(client):
    spring = TermFactory(
        code="2026S", name="Spring 2026", starts_on=date(2026, 2, 9), ends_on=date(2026, 6, 15), status=Term.Status.CLOSED
    )
    a = one_lo_class(students_scores=[(None, 50), (None, 70), (None, 90)], term=spring)
    head = UserFactory()
    MembershipFactory(user=head, program=a.program, role="head")
    client.force_login(head)

    response = client.get(reverse("reports:department"))

    html = response.content.decode()
    assert "Average PO score" in html
    assert "Meeting the threshold" in html
    assert "POs needing attention" in html
    kpis = response.context["kpis"]
    assert (kpis.avg_score, kpis.rate) == (Decimal("70.0"), Decimal("66.7"))
    assert [p.number for p in kpis.attention] == [1]  # one course, total weight 3: under-covered


@pytest.mark.django_db
def test_filter_change_refreshes_page_head_exports_out_of_band(client):
    """The exports sit in the page head, outside #dashboard-body; an HTMX filter change must still hand them
    the new filters (as before the redesign, when they were inside the body)."""
    spring = TermFactory(
        code="2026S", name="Spring 2026", starts_on=date(2026, 2, 9), ends_on=date(2026, 6, 15), status=Term.Status.CLOSED
    )
    TermFactory(code="2026F", name="Fall 2026", starts_on=date(2026, 9, 14), ends_on=date(2027, 1, 22), status=Term.Status.OPEN)
    a = one_lo_class(students_scores=[(None, 50)], term=spring)
    head = UserFactory()
    MembershipFactory(user=head, program=a.program, role="head")
    client.force_login(head)

    full = client.get(reverse("reports:department")).content.decode()
    partial = client.get(
        reverse("reports:department"),
        {"f": "1", "term_from": "2026S", "term_to": "2026F"},
        headers={"HX-Request": "true"},
    ).content.decode()

    assert "hx-swap-oob" not in full
    assert full.count('id="export-area"') == 1
    assert 'id="export-area" hx-swap-oob="true"' in partial
    assert 'id="dept-scope" hx-swap-oob="true"' in partial
    assert '<input type="hidden" name="term_to" value="2026F">' in partial
    assert "Spring 2026 – Fall 2026" in partial
