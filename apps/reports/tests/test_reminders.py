"""S8-03: completion deadline and reminder emails (T2.2)."""

from datetime import date
from types import SimpleNamespace

import pytest
from django.core import mail
from django.urls import reverse

from apps.catalog.models import Term
from apps.catalog.selectors import setup_status
from apps.core.tests.factories import MembershipFactory, OfferingFactory, TermFactory, UserFactory
from apps.core.tests.scenarios import elif_scenario
from apps.reports.models import CompletionDeadline, ReminderLog, ReminderPreference
from apps.reports.reminders import build_reminders, pending_items
from apps.reports.tasks import send_completion_reminders, unsubscribe_token

pytestmark = pytest.mark.django_db

DUE = date(2026, 11, 20)
TODAY = date(2026, 11, 21)


@pytest.fixture
def gap(monkeypatch, settings):
    """An open term past its deadline with one empty offering."""
    monkeypatch.setattr("django.utils.timezone.localdate", lambda *args, **kwargs: TODAY)
    settings.SITE_URL = "https://polaris.test"
    term = TermFactory()
    CompletionDeadline.objects.create(term=term, due_on=DUE, set_by=UserFactory())
    instructor = UserFactory()
    offering = OfferingFactory(term=term, instructors=[instructor])
    return SimpleNamespace(term=term, offering=offering, instructor=instructor)


def test_empty_offering_lists_missing_steps(gap):
    items = pending_items(setup_status(gap.offering), require_all_published=False)
    assert items == ["Add learning outcomes", "Add assessments"]


def test_complete_offering_has_nothing_pending():
    s = elif_scenario()
    assert pending_items(setup_status(s.offering), require_all_published=True) == []


def test_reminders_start_the_day_after_the_deadline(gap):
    assert build_reminders(gap.term, DUE) == []
    assert len(build_reminders(gap.term, TODAY)) == 1


def test_one_email_per_instructor_per_day(gap):
    assert send_completion_reminders() == 1
    assert send_completion_reminders() == 0
    assert len(mail.outbox) == 1
    body = mail.outbox[0].body
    assert "Add learning outcomes" in body
    assert f"https://polaris.test/offerings/{gap.offering.pk}/" in body
    assert ReminderLog.objects.count() == 1


def test_two_courses_one_email(gap):
    OfferingFactory(term=gap.term, instructors=[gap.instructor])
    send_completion_reminders()
    assert len(mail.outbox) == 1
    assert len(ReminderLog.objects.get().items) == 2


def test_opted_out_instructor_gets_nothing(gap):
    ReminderPreference.objects.create(user=gap.instructor, enabled=False)
    assert send_completion_reminders() == 0
    assert not mail.outbox


def test_closed_term_sends_nothing(gap):
    gap.term.status = Term.Status.CLOSED
    gap.term.save()
    assert send_completion_reminders() == 0


def test_head_sets_deadline(client):
    s = elif_scenario()
    head = UserFactory()
    MembershipFactory(user=head, program=s.program, role="head")
    client.force_login(head)
    url = reverse("reports:term_deadline", kwargs={"term_id": s.offering.term_id})
    assert client.post(url, {"due_on": "2026-11-20"}).status_code == 302
    assert CompletionDeadline.objects.get(term=s.offering.term).due_on == DUE
    assert client.get(url).status_code == 200


def test_unsubscribe_needs_post(client, gap):
    url = reverse("reports:reminders_unsubscribe", kwargs={"token": unsubscribe_token(gap.instructor)})
    assert client.get(url).status_code == 200
    assert not ReminderPreference.objects.exists()
    client.post(url, {"enabled": "0"})
    assert ReminderPreference.objects.get(user=gap.instructor).enabled is False


def test_tampered_token_is_rejected(client):
    url = reverse("reports:reminders_unsubscribe", kwargs={"token": "1:forged"})
    assert client.get(url).status_code == 400
