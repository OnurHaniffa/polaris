from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.ingestion.models import IngestionJob

PDF_BYTES = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


def _upload(client, offering, name="CSE311 syllabus.pdf", data=PDF_BYTES):
    return client.post(reverse("ingestion:start", args=[offering.pk]), {"file": SimpleUploadedFile(name, data)})


def test_upload_creates_pending_job_and_enqueues_after_commit(client, wizard, monkeypatch, django_capture_on_commit_callbacks):
    queued = []
    monkeypatch.setattr("apps.ingestion.tasks.run_syllabus_extraction.delay", queued.append)
    client.force_login(wizard.instructor)
    with django_capture_on_commit_callbacks(execute=True):
        resp = _upload(client, wizard.offering)
    job = IngestionJob.objects.get()
    assert resp.status_code == 302
    assert resp.url == reverse("ingestion:job", args=[job.pk])
    assert job.status == IngestionJob.Status.PENDING
    assert job.original_filename == "CSE311 syllabus.pdf"
    assert job.file.name.endswith(".pdf") and "syllabus" not in job.file.name  # random name
    assert queued == [job.pk]


def test_upload_rejects_wrong_type_by_content(client, wizard):
    client.force_login(wizard.instructor)
    resp = _upload(client, wizard.offering, name="fake.pdf", data=b"not a pdf at all")
    assert resp.status_code == 200
    assert "Please upload a PDF" in resp.content.decode()
    assert not IngestionJob.objects.exists()


def test_upload_rejects_files_over_20_mb(client, wizard):
    client.force_login(wizard.instructor)
    big = PDF_BYTES + b"0" * (20 * 1024 * 1024)
    resp = _upload(client, wizard.offering, data=big)
    assert "larger than 20 MB" in resp.content.decode()


def test_daily_limit(client, wizard, monkeypatch):
    monkeypatch.setattr("apps.ingestion.tasks.run_syllabus_extraction.delay", lambda pk: None)
    client.force_login(wizard.instructor)
    for _ in range(10):
        _upload(client, wizard.offering)
    resp = _upload(client, wizard.offering)
    assert "10 syllabi in the last 24 hours" in resp.content.decode()
    assert IngestionJob.objects.count() == 10


def test_other_instructor_gets_404(client, wizard):
    from apps.core.tests.factories import UserFactory

    client.force_login(UserFactory())
    assert client.get(reverse("ingestion:start", args=[wizard.offering.pk])).status_code == 404
