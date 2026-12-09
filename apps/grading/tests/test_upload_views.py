import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.core.tests.factories import OfferingFactory, UserFactory
from apps.grading.models import Grade
from apps.grading.tests.golden import GRADES_DIR
from apps.ingestion.models import IngestionJob

pytestmark = pytest.mark.django_db


def test_full_flow_as_the_instructor(client, upload_course):
    c = upload_course
    client.force_login(c.instructor)
    url = reverse("grading:upload", kwargs={"offering_id": c.offering.pk})
    assert client.get(url).status_code == 200

    file = SimpleUploadedFile("clean.csv", (GRADES_DIR / "clean.csv").read_bytes(), content_type="text/csv")
    response = client.post(url, {"file": file})
    job = IngestionJob.objects.get()
    map_url = reverse("grading:upload_map", kwargs={"offering_id": c.offering.pk, "job_id": job.pk})
    assert response.status_code == 302 and response.url == map_url

    page = client.get(map_url)
    assert page.status_code == 200 and "Student number" in page.content.decode()

    response = client.post(
        map_url,
        {"col_0": "student", "col_1": "", "col_2": str(c.midterm.pk), "col_3": str(c.project.pk), "col_4": str(c.quiz.pk)},
    )
    preview_url = reverse("grading:upload_preview", kwargs={"offering_id": c.offering.pk, "job_id": job.pk})
    assert response.url == preview_url
    preview = client.get(preview_url)
    assert preview.context["summary"]["create"] == 17
    assert "grades will be created" in preview.content.decode()
    assert Grade.objects.count() == 0  # still nothing saved

    response = client.post(reverse("grading:upload_confirm", kwargs={"offering_id": c.offering.pk, "job_id": job.pk}))
    assert response.url == reverse("grading:sheet", kwargs={"offering_id": c.offering.pk})
    assert Grade.objects.count() == 17


def test_mapping_needs_exactly_one_student_column(client, upload_course):
    c = upload_course
    client.force_login(c.instructor)
    client.post(
        reverse("grading:upload", kwargs={"offering_id": c.offering.pk}),
        {"file": SimpleUploadedFile("clean.csv", (GRADES_DIR / "clean.csv").read_bytes())},
    )
    job = IngestionJob.objects.get()
    response = client.post(
        reverse("grading:upload_map", kwargs={"offering_id": c.offering.pk, "job_id": job.pk}),
        {"col_0": "", "col_2": str(c.midterm.pk)},
    )
    assert response.status_code == 200
    assert "exactly one column" in response.content.decode()


def test_wrong_file_type_is_refused(client, upload_course):
    client.force_login(upload_course.instructor)
    response = client.post(
        reverse("grading:upload", kwargs={"offering_id": upload_course.offering.pk}),
        {"file": SimpleUploadedFile("grades.xls", b"\xd0\xcf\x11\xe0old excel")},
    )
    assert response.status_code == 200
    assert "Save as" in response.content.decode()
    assert not IngestionJob.objects.exists()


def test_a_student_gets_404(client, upload_course):
    client.force_login(UserFactory())
    response = client.get(reverse("grading:upload", kwargs={"offering_id": upload_course.offering.pk}))
    assert response.status_code == 404


def test_another_course_cannot_open_this_job(client, upload_course):
    c = upload_course
    client.force_login(c.instructor)
    client.post(
        reverse("grading:upload", kwargs={"offering_id": c.offering.pk}),
        {"file": SimpleUploadedFile("clean.csv", (GRADES_DIR / "clean.csv").read_bytes())},
    )
    job = IngestionJob.objects.get()
    other = OfferingFactory()
    other.instructors.add(c.instructor)  # same instructor, other course
    url = reverse("grading:upload_preview", kwargs={"offering_id": other.pk, "job_id": job.pk})
    assert client.get(url).status_code == 404


def test_confirm_rejects_get(client, upload_course):
    client.force_login(upload_course.instructor)
    url = reverse("grading:upload_confirm", kwargs={"offering_id": upload_course.offering.pk, "job_id": 1})
    assert client.get(url).status_code == 405
