"""Opening a term must give every student of the program a stored row for it, not only the
students enrolled in that term's offerings (follow-up review of #70, item I2)."""

import datetime

import pytest

from apps.catalog.models import Term
from apps.catalog.services import set_term_status
from apps.core.tests.factories import CourseFactory, EnrollmentFactory, OfferingFactory, TermFactory, UserFactory
from apps.core.tests.scenarios import small_department
from apps.scoring.aggregates import program_po_summary
from apps.scoring.snapshots import refresh_views, snapshot_offering

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def snapshots_on(settings):
    settings.USE_SCORE_SNAPSHOTS = True
    settings.CELERY_TASK_ALWAYS_EAGER = True


def _summary(settings, program, terms, *, snapshots):
    settings.USE_SCORE_SNAPSHOTS = snapshots
    try:
        return {
            s.po.number: (s.n_evidence, None if s.mean is None else round(s.mean, 1))
            for s in program_po_summary(program, terms=terms, include_open_terms=True)
        }
    finally:
        settings.USE_SCORE_SNAPSHOTS = True


def _department(*, new_offering):
    data = small_department()
    planned = TermFactory(
        code="2026X", name="Fall X", starts_on=datetime.date(2026, 9, 28), ends_on=datetime.date(2027, 1, 22), status="planned"
    )
    if new_offering:
        offering = OfferingFactory(course=CourseFactory(program=data.program, code="CSE 201"), term=planned)
        EnrollmentFactory(offering=offering, student=data.students[0])  # only one student takes a course in it
    for offering in data.offerings:
        snapshot_offering(offering)
    refresh_views()
    return data, planned


@pytest.mark.parametrize("new_offering", [True, False], ids=["one-student-enrolled", "no-offerings-yet"])
def test_department_summary_after_opening_a_term_matches_the_live_engine(settings, new_offering):
    data, planned = _department(new_offering=new_offering)
    set_term_status(UserFactory(), planned, Term.Status.OPEN)
    terms = [data.term, planned]
    assert _summary(settings, data.program, terms, snapshots=True) == _summary(settings, data.program, terms, snapshots=False)
