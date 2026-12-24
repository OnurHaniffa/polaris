"""S8-01: clone another term's setup (T2.1)."""

from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.catalog.models import Term
from apps.core.models import AuditEvent
from apps.core.tests.factories import (
    OfferingFactory,
    ProgramOutcomeFactory,
    ProgramOutcomeSetFactory,
    TermFactory,
)
from apps.core.tests.scenarios import elif_scenario
from apps.grading.models import Grade
from apps.outcomes.models import Assessment, LOPOWeight, Source
from apps.outcomes.services import clone_setup

pytestmark = pytest.mark.django_db


@pytest.fixture
def world():
    s = elif_scenario()
    term = TermFactory(
        code="2027S",
        name="Spring 2027",
        status=Term.Status.OPEN,
        starts_on=date(2027, 2, 8),
        ends_on=date(2027, 6, 11),
    )
    target = OfferingFactory(course=s.offering.course, term=term, instructors=[s.instructor])
    return s, target


def test_clone_copies_structure_not_grades(world):
    s, target = world
    result = clone_setup(s.instructor, target, s.offering)

    assert (result.los, result.assessments) == (2, 2)
    assert result.assessment_lo_weights == 4
    assert result.lo_po_weights == 3
    assert target.learning_outcomes.filter(source=Source.CLONED).count() == 2
    assert not Grade.objects.filter(assessment__offering=target).exists()
    assert all(a.published_at is None and a.due_date is None for a in Assessment.objects.filter(offering=target))
    target.refresh_from_db()
    assert target.cloned_from_id == s.offering.pk


def test_ai_suggested_link_stays_flagged(world):
    s, target = world
    LOPOWeight.objects.filter(learning_outcome=s.lo1).update(source=Source.AI_SUGGESTED)
    clone_setup(s.instructor, target, s.offering)
    links = LOPOWeight.objects.filter(learning_outcome__offering=target)
    assert links.filter(source=Source.AI_SUGGESTED).count() == 1
    assert links.filter(source=Source.CLONED).count() == 2


def test_clone_refuses_non_empty_target(world):
    s, target = world
    clone_setup(s.instructor, target, s.offering)
    with pytest.raises(ValidationError):
        clone_setup(s.instructor, target, s.offering)


def test_clone_refuses_closed_term(world):
    s, target = world
    target.term.status = Term.Status.CLOSED
    target.term.save()
    with pytest.raises(ValidationError):
        clone_setup(s.instructor, target, s.offering)


def test_links_to_inactive_po_set_are_dropped(world):
    s, target = world
    s.program.po_sets.update(is_active=False)
    new_set = ProgramOutcomeSetFactory(program=s.program, effective_from_year=2027, is_active=True)
    ProgramOutcomeFactory(po_set=new_set, number=1)
    result = clone_setup(s.instructor, target, s.offering)
    assert (result.lo_po_weights, result.dropped_lo_po_weights) == (0, 3)
    assert not LOPOWeight.objects.filter(learning_outcome__offering=target).exists()


def test_clone_writes_one_audit_event(world):
    s, target = world
    clone_setup(s.instructor, target, s.offering)
    event = AuditEvent.objects.get(offering=target, action="offering.clone")
    assert event.after["source_offering"] == s.offering.pk


def test_setup_page_offers_clone_only_while_empty(client, world):
    s, target = world
    client.force_login(s.instructor)
    url = reverse("outcomes:setup", kwargs={"offering_id": target.pk})
    assert "Copy setup" in client.get(url).content.decode()
    clone_setup(s.instructor, target, s.offering)
    assert "Copy setup" not in client.get(url).content.decode()


@pytest.mark.parametrize("source_id", ["", "abc", "999999"])
def test_view_404s_for_bad_source(client, world, source_id):
    s, target = world
    client.force_login(s.instructor)
    url = reverse("outcomes:clone", kwargs={"offering_id": target.pk})
    assert client.post(url, {"source_id": source_id}).status_code == 404


def test_view_404s_for_another_course(client, world):
    s, target = world
    other = OfferingFactory(instructors=[s.instructor])
    client.force_login(s.instructor)
    url = reverse("outcomes:clone", kwargs={"offering_id": target.pk})
    assert client.post(url, {"source_id": other.pk}).status_code == 404


def test_view_clones_and_redirects_to_mapping(client, world):
    s, target = world
    client.force_login(s.instructor)
    url = reverse("outcomes:clone", kwargs={"offering_id": target.pk})
    response = client.post(url, {"source_id": s.offering.pk})
    assert response.status_code == 302
    assert response.url == reverse("outcomes:mapping", kwargs={"offering_id": target.pk})
