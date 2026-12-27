"""The OBS import job end to end: every way it can end leaves the job READY, FAILED or DISCARDED,
and it shares the upload path's daily limit and audit trail (follow-up review of #70)."""

from datetime import timedelta

import httpx
import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import ProgramMembership
from apps.core.models import AuditEvent
from apps.core.tests.factories import MembershipFactory, OfferingFactory, UserFactory
from apps.ingestion import tasks
from apps.ingestion.forms import ObsImportForm
from apps.ingestion.models import IngestionJob
from apps.ingestion.obs import validate_obs_url
from apps.ingestion.services import DAILY_UPLOAD_LIMIT, create_obs_job

URL = "https://obs.acibadem.edu.tr/oibs/bologna/progCourseDetails.aspx?lang=en"
LONG_HTML = (
    "<html><body>" + "".join(f"<p>Learning outcome {i}: explain design choices.</p>" for i in range(20)) + "</body></html>"
)


@pytest.fixture
def world(db, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    offering = OfferingFactory()
    instructor = UserFactory()
    MembershipFactory(user=instructor, program=offering.course.program, role=ProgramMembership.Role.INSTRUCTOR)
    offering.instructors.add(instructor)
    return offering, instructor


def _job(world):
    offering, instructor = world
    return create_obs_job(instructor, offering, URL)


def test_unreachable_obs_fails_the_job_after_the_last_retry(world, monkeypatch):
    job = _job(world)

    def down(url):
        raise httpx.ConnectTimeout("timed out")

    monkeypatch.setattr(tasks, "fetch_obs_page", down)
    tasks.run_obs_import.apply(args=[job.pk], retries=tasks.run_obs_import.max_retries)
    job.refresh_from_db()
    assert job.status == IngestionJob.Status.FAILED
    assert "OBS" in job.error


def test_unexpected_error_during_obs_fetch_fails_the_job(world, monkeypatch):
    job = _job(world)

    def broken(url):
        raise RuntimeError("parser bug")

    monkeypatch.setattr(tasks, "fetch_obs_page", broken)
    with pytest.raises(RuntimeError):
        tasks.run_obs_import.apply(args=[job.pk])
    job.refresh_from_db()
    assert job.status == IngestionJob.Status.FAILED
    assert job.error == tasks.UNEXPECTED


def test_fetched_page_is_handed_to_the_queued_extraction(world, monkeypatch):
    job = _job(world)
    queued = []
    monkeypatch.setattr(tasks, "fetch_obs_page", lambda url: LONG_HTML)
    monkeypatch.setattr(tasks.run_syllabus_extraction, "delay", lambda job_id: queued.append(job_id))
    tasks.run_obs_import.apply(args=[job.pk])
    job.refresh_from_db()
    assert queued == [job.pk]  # through the queue, so the extraction's own retries and failure handling apply
    assert job.file.name.endswith(".txt")


def test_discard_during_obs_fetch_is_not_overwritten(world, monkeypatch):
    job = _job(world)

    def discarded_then_503(url):
        IngestionJob.objects.filter(pk=job.pk).update(status=IngestionJob.Status.DISCARDED)
        request = httpx.Request("GET", url)
        raise httpx.HTTPStatusError("503", request=request, response=httpx.Response(503, request=request))

    monkeypatch.setattr(tasks, "fetch_obs_page", discarded_then_503)
    tasks.run_obs_import.apply(args=[job.pk])
    job.refresh_from_db()
    assert job.status == IngestionJob.Status.DISCARDED


def test_obs_import_counts_toward_the_daily_limit(world):
    offering, instructor = world
    for _ in range(DAILY_UPLOAD_LIMIT):
        create_obs_job(instructor, offering, URL)
    with pytest.raises(ValidationError):
        create_obs_job(instructor, offering, URL)


def test_obs_jobs_older_than_a_day_do_not_count(world):
    offering, instructor = world
    for _ in range(DAILY_UPLOAD_LIMIT):
        create_obs_job(instructor, offering, URL)
    IngestionJob.objects.update(created_at=timezone.now() - timedelta(days=2))
    create_obs_job(instructor, offering, URL)


def test_obs_import_is_audited(world):
    job = _job(world)
    event = AuditEvent.objects.get(action="syllabus.upload")
    assert event.after == {"obs_url": URL}
    assert str(job.pk) in str(event.entity_id)


def test_obs_link_with_a_bad_port_is_a_validation_error():
    with pytest.raises(ValidationError):
        validate_obs_url("https://obs.acibadem.edu.tr:99999/oibs/x")
    assert not ObsImportForm({"url": "https://obs.acibadem.edu.tr:99999/oibs/x"}).is_valid()


def test_obs_view_over_the_limit_shows_a_message_not_a_500(world, client):
    offering, instructor = world
    for _ in range(DAILY_UPLOAD_LIMIT):
        create_obs_job(instructor, offering, URL)
    client.force_login(instructor)
    response = client.post(reverse("ingestion:start_obs", kwargs={"offering_id": offering.pk}), {"url": URL})
    assert response.status_code == 400
    assert "24 hours" in response.content.decode()


def test_obs_view_rejected_link_keeps_the_page_context(world, client):
    offering, instructor = world
    _job(world)
    client.force_login(instructor)
    response = client.post(reverse("ingestion:start_obs", kwargs={"offering_id": offering.pk}), {"url": "https://evil.com/"})
    assert response.status_code == 400
    assert "has_setup" in response.context
    assert len(response.context["recent_jobs"]) == 1
