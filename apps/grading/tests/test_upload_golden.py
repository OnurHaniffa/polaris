import io
import time

import pytest

from apps.core.tests.factories import EnrollmentFactory, UserFactory
from apps.grading.models import Grade
from apps.grading.tests.golden import GRADES_DIR, assert_matches_golden
from apps.grading.upload import dry_run, guess_mapping, read_table


def plan_for(course, filename):
    with (GRADES_DIR / filename).open("rb") as handle:
        rows = read_table(handle)
    mapping = guess_mapping(rows[0], list(course.offering.assessments.all()), rows[1:51])
    return dry_run(rows, mapping, course.offering)


@pytest.mark.django_db
def test_clean_file_golden(upload_course):
    report = plan_for(upload_course, "clean.csv")
    assert_matches_golden(report.to_dict(include_ids=False), "clean")
    assert not report.has_blocking_errors


@pytest.mark.django_db
def test_messy_csv_golden(messy_existing):
    report = plan_for(messy_existing, "messy.csv")
    assert_matches_golden(report.to_dict(include_ids=False), "messy")
    assert report.has_blocking_errors


@pytest.mark.django_db
def test_messy_xlsx_gives_the_same_report_as_the_csv(messy_existing):
    assert plan_for(messy_existing, "messy.xlsx").to_dict() == plan_for(messy_existing, "messy.csv").to_dict()


@pytest.mark.django_db
def test_dry_run_writes_nothing(messy_existing):
    before = list(Grade.objects.order_by("pk").values_list("pk", "score", "is_excused"))
    plan_for(messy_existing, "messy.csv")
    assert list(Grade.objects.order_by("pk").values_list("pk", "score", "is_excused")) == before


@pytest.mark.django_db
def test_200_rows_in_three_queries_and_under_two_seconds(upload_course, django_assert_max_num_queries):
    lines = ["Student No,Midterm I,Project,Quiz 1"]
    for n in range(7, 207):
        student = UserFactory(student_number=f"2026-{n:04d}")
        EnrollmentFactory(offering=upload_course.offering, student=student)
        lines.append(f"2026-{n:04d},{n % 100},{(n * 7) % 100},{n % 20}")
    rows = read_table(io.BytesIO("\n".join(lines).encode()))
    mapping = guess_mapping(rows[0], list(upload_course.offering.assessments.all()), rows[1:51])
    started = time.perf_counter()
    with django_assert_max_num_queries(3):
        report = dry_run(rows, mapping, upload_course.offering)
    assert time.perf_counter() - started < 2
    assert report.summary()["create"] == 600
