from datetime import timedelta

import pytest
from django.core.files.base import ContentFile
from django.urls import reverse
from django.utils import timezone

from apps.core.tests.factories import MembershipFactory, UserFactory
from apps.core.tests.scenarios import elif_scenario
from apps.reports import tasks
from apps.reports.models import ExportJob

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media_in_tmp(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def setup(client):
    s = elif_scenario(published=True)
    teacher = UserFactory()
    s.offering.instructors.add(teacher)
    MembershipFactory(user=teacher, program=s.offering.course.program, role="instructor")
    client.force_login(teacher)
    s.teacher, s.client = teacher, client
    return s


def test_course_xlsx_export_end_to_end(setup, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        response = setup.client.post(
            reverse("reports:course_export", args=[setup.offering.pk, "xlsx"]), headers={"HX-Request": "true"}
        )
    job = ExportJob.objects.get()

    assert response.status_code == 200
    assert "Building" in response.content.decode()  # the POST answers before on_commit runs the task
    assert job.status == ExportJob.Status.DONE
    assert job.created_by == setup.teacher
    status_page = setup.client.get(reverse("reports:export_status", args=[job.pk]), headers={"HX-Request": "true"})
    assert "Download Excel" in status_page.content.decode()

    download = setup.client.get(reverse("reports:export_status", args=[job.pk]), {"download": "1"})
    assert download.status_code == 200
    assert download["Content-Disposition"].startswith("attachment")
    assert b"".join(download.streaming_content)[:2] == b"PK"


def test_non_htmx_post_redirects_to_status_page(setup, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        response = setup.client.post(reverse("reports:course_export", args=[setup.offering.pk, "xlsx"]))
    assert response.status_code == 302
    assert response["Location"] == reverse("reports:export_status", args=[ExportJob.objects.get().pk])


def test_unknown_format_is_404(setup):
    assert setup.client.post(reverse("reports:course_export", args=[setup.offering.pk, "docx"])).status_code == 404


def test_someone_elses_export_is_404(setup, client):
    job = ExportJob.objects.create(kind="course", fmt="pdf", offering=setup.offering, created_by=UserFactory())
    assert setup.client.get(reverse("reports:export_status", args=[job.pk])).status_code == 404


def test_pending_job_keeps_polling_and_done_job_stops(setup):
    job = ExportJob.objects.create(kind="course", fmt="pdf", offering=setup.offering, created_by=setup.teacher)
    url = reverse("reports:export_status", args=[job.pk])

    pending = setup.client.get(url, headers={"HX-Request": "true"}).content.decode()
    assert 'hx-trigger="every 2s"' in pending

    job.status = ExportJob.Status.DONE
    job.file.save("x.pdf", ContentFile(b"%PDF-1.7"), save=False)
    job.save()
    done = setup.client.get(url, headers={"HX-Request": "true"}).content.decode()
    assert "hx-trigger" not in done
    assert "Download PDF" in done


def test_failure_ends_in_failed_with_message(setup, monkeypatch):
    job = ExportJob.objects.create(kind="course", fmt="pdf", offering=setup.offering, created_by=setup.teacher)

    def boom(_job):
        raise RuntimeError("pango exploded")

    monkeypatch.setattr("apps.reports.exports.render_export", boom)
    tasks.build_export(job.pk)
    job.refresh_from_db()

    assert job.status == ExportJob.Status.FAILED
    assert "pango exploded" in job.error
    page = setup.client.get(reverse("reports:export_status", args=[job.pk])).content.decode()
    assert "couldn't build this report" in page
    assert "pango" not in page


def test_build_is_idempotent(setup, monkeypatch):
    job = ExportJob.objects.create(
        kind="course", fmt="pdf", offering=setup.offering, created_by=setup.teacher, status=ExportJob.Status.DONE
    )
    monkeypatch.setattr("apps.reports.exports.render_export", lambda _job: pytest.fail("a DONE job must not be rebuilt"))
    assert tasks.build_export(job.pk) == ExportJob.Status.DONE


def test_purge_deletes_old_files_only(setup, tmp_path):
    old = ExportJob.objects.create(kind="course", fmt="pdf", offering=setup.offering, created_by=setup.teacher)
    old.file.save("old.pdf", ContentFile(b"%PDF"), save=True)
    ExportJob.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=8))
    new = ExportJob.objects.create(kind="course", fmt="pdf", offering=setup.offering, created_by=setup.teacher)
    old_path = tmp_path / old.file.name

    assert tasks.purge_old_exports() == 1
    assert not old_path.exists()
    assert list(ExportJob.objects.values_list("pk", flat=True)) == [new.pk]


def test_beat_schedule_runs_purge_nightly(settings):
    entry = settings.CELERY_BEAT_SCHEDULE["delete-old-exports"]
    assert entry["task"] == "apps.reports.tasks.purge_old_exports"
    assert (entry["schedule"].hour, entry["schedule"].minute) == ({3}, {15})
    assert settings.CELERY_TIMEZONE == "Europe/Istanbul"


def test_head_department_export_carries_filters(client, django_capture_on_commit_callbacks):
    s = elif_scenario(published=True)
    head = UserFactory()
    MembershipFactory(user=head, program=s.offering.course.program, role="head")
    client.force_login(head)

    with django_capture_on_commit_callbacks(execute=True):
        client.post(reverse("reports:department_export", args=["xlsx"]), {"f": "1", "cohort": ""}, headers={"HX-Request": "true"})
    job = ExportJob.objects.get()

    assert job.kind == ExportJob.Kind.DEPARTMENT
    assert job.params["closed_only"] == ""
    assert job.status == ExportJob.Status.DONE
