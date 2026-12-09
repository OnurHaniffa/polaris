import pytest
from django.core.files.base import ContentFile
from django.urls import reverse

from apps.ingestion.models import IngestionJob


@pytest.fixture
def make_job(wizard):
    def make(status, **extra):
        return IngestionJob.objects.create(
            offering=wizard.offering,
            kind=IngestionJob.Kind.SYLLABUS,
            status=status,
            file=ContentFile(b"%PDF-1.4", name="x.pdf"),
            original_filename="cse311.pdf",
            created_by=wizard.instructor,
            **extra,
        )

    return make


@pytest.mark.parametrize("status", ["pending", "processing"])
def test_running_job_keeps_polling(client, wizard, make_job, status):
    job = make_job(status)
    client.force_login(wizard.instructor)
    html = client.get(reverse("ingestion:status", args=[job.pk]), HTTP_HX_REQUEST="true").content.decode()
    assert 'hx-trigger="every 2s"' in html
    assert "<html" not in html  # partial only


@pytest.mark.xfail(strict=True, reason="needs the review screen, S6-02")
def test_ready_job_redirects_htmx_to_review(client, wizard, make_job):
    job = make_job("ready", result={})
    client.force_login(wizard.instructor)
    resp = client.get(reverse("ingestion:status", args=[job.pk]), HTTP_HX_REQUEST="true")
    assert resp["HX-Redirect"] == reverse("ingestion:review", args=[job.pk])


def test_failed_job_stops_polling_and_offers_manual_setup(client, wizard, make_job):
    job = make_job("failed", error="This doesn't look like a course syllabus")
    client.force_login(wizard.instructor)
    html = client.get(reverse("ingestion:status", args=[job.pk]), HTTP_HX_REQUEST="true").content.decode()
    assert "hx-trigger" not in html
    assert "This doesn&#x27;t look like a course syllabus" in html
    assert reverse("outcomes:setup", args=[wizard.offering.pk]) in html


def test_job_page_is_404_for_a_student(client, wizard, make_job):
    from apps.core.tests.factories import UserFactory

    job = make_job("pending")
    client.force_login(UserFactory())
    assert client.get(reverse("ingestion:job", args=[job.pk])).status_code == 404
