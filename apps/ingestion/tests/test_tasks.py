from decimal import Decimal
from types import SimpleNamespace

import httpx2  # the HTTP library the OpenAI SDK is built on
import openai
import pytest
from celery.exceptions import Retry
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.catalog.models import ProgramOutcome, ProgramOutcomeSet
from apps.core.tests.factories import OfferingFactory, ProgramOutcomeSetFactory, UserFactory
from apps.ingestion import tasks
from apps.ingestion.extraction import ExtractionError
from apps.ingestion.models import IngestionJob
from apps.ingestion.tests.fixtures import cse311
from apps.ingestion.validation import NOT_A_SYLLABUS

PDF = b"%PDF-1.7\n1 0 obj <<>> endobj\ntrailer <<>>\n%%EOF\n"


@pytest.fixture
def job(db, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    offering = OfferingFactory()
    program = offering.course.program
    po_set = ProgramOutcomeSet.objects.filter(program=program, is_active=True).first() or ProgramOutcomeSetFactory(
        program=program, is_active=True
    )
    for number in range(1, 12):
        ProgramOutcome.objects.get_or_create(
            po_set=po_set,
            number=number,
            defaults={"short_name": f"Outcome {number}", "description": f"Official wording of PO {number}."},
        )
    return IngestionJob.objects.create(
        offering=offering,
        kind=IngestionJob.Kind.SYLLABUS,
        original_filename="syllabus.pdf",
        file=SimpleUploadedFile("syllabus.pdf", PDF),
        created_by=UserFactory(),
    )


def fake_response(model="gpt-5-mini-2025-08-07"):
    return SimpleNamespace(
        model=model, _request_id="req_011CTest", usage=SimpleNamespace(input_tokens=12_000, output_tokens=6_000)
    )


REQUEST = httpx2.Request("POST", "https://api.openai.com/v1/responses")


def api_error(cls, status, body=None):
    # body is the inner {"code": ..., "message": ...}: the SDK unwraps {"error": {...}} before raising.
    return cls("boom", response=httpx2.Response(status, request=REQUEST), body=body)


def run(job, **kwargs):
    tasks.run_syllabus_extraction.apply(args=[job.pk], **kwargs)
    job.refresh_from_db()
    return job


def test_success_stores_draft_usage_and_cost(job, monkeypatch):
    seen = {}

    def fake_extract(path, media_type, po_list_text):
        seen.update(media_type=media_type, po_list=po_list_text)
        return cse311(), fake_response()

    monkeypatch.setattr(tasks, "extract_syllabus", fake_extract)
    job = run(job)
    assert job.status == IngestionJob.Status.READY
    assert seen["media_type"] == "application/pdf"
    assert seen["po_list"].splitlines()[10] == "PO 11: Official wording of PO 11."
    assert (job.input_tokens, job.output_tokens) == (12_000, 6_000)
    assert job.cost_usd == Decimal("0.0150")  # 12k × $0.25/M + 6k × $2/M
    assert job.request_id == "req_011CTest" and job.model == "gpt-5-mini-2025-08-07"
    assert job.result["prompt_version"] == tasks.PROMPT_VERSION
    assert len(job.result["draft"]["los"]) == 4
    assert job.warnings == []


def test_extraction_error_fails_with_its_message(job, monkeypatch):
    def refuse(*args):
        raise ExtractionError("The document could not be processed. Please set up the course manually.")

    monkeypatch.setattr(tasks, "extract_syllabus", refuse)
    job = run(job)
    assert job.status == IngestionJob.Status.FAILED
    assert job.error.startswith("The document could not be processed")


def test_not_a_syllabus_fails_but_usage_is_kept(job, monkeypatch):
    menu = cse311(is_course_syllabus=False, learning_outcomes=[], assessments=[], lo_po_links=[])
    monkeypatch.setattr(tasks, "extract_syllabus", lambda *a: (menu, fake_response()))
    job = run(job)
    assert (job.status, job.error) == (IngestionJob.Status.FAILED, NOT_A_SYLLABUS)
    assert job.input_tokens == 12_000  # we still paid for the call


def test_rate_limit_schedules_a_retry(job, monkeypatch):
    def limited(*args):
        raise api_error(openai.RateLimitError, 429)

    monkeypatch.setattr(tasks, "extract_syllabus", limited)
    with pytest.raises(Retry):  # eager mode raises the retry instead of sleeping
        tasks.run_syllabus_extraction.apply(args=[job.pk])
    job.refresh_from_db()
    assert job.status == IngestionJob.Status.PROCESSING


@pytest.mark.parametrize(
    "error",
    [
        api_error(openai.InternalServerError, 500),
        api_error(openai.InternalServerError, 503),
        openai.APIConnectionError(request=REQUEST),
        openai.APITimeoutError(request=REQUEST),
    ],
)
def test_last_retry_fails_with_a_friendly_message(job, monkeypatch, error):
    def broken(*args):
        raise error

    monkeypatch.setattr(tasks, "extract_syllabus", broken)
    job = run(job, retries=tasks.MAX_RETRIES)  # pretend this is the 5th attempt
    assert (job.status, job.error) == (IngestionJob.Status.FAILED, tasks.UNAVAILABLE)


def test_bad_request_is_not_retried(job, monkeypatch):
    calls = []

    def bad(*args):
        calls.append(1)
        raise api_error(openai.BadRequestError, 400)

    monkeypatch.setattr(tasks, "extract_syllabus", bad)
    job = run(job)
    assert (job.status, job.error, len(calls)) == (IngestionJob.Status.FAILED, tasks.BAD_FILE, 1)


def test_context_too_long_fails_as_too_large(job, monkeypatch):
    calls = []

    def too_long(*args):
        calls.append(1)
        raise api_error(openai.BadRequestError, 400, body={"code": "context_length_exceeded", "message": "too long"})

    monkeypatch.setattr(tasks, "extract_syllabus", too_long)
    job = run(job)
    assert (job.status, job.error, len(calls)) == (IngestionJob.Status.FAILED, tasks.TOO_LARGE, 1)


@pytest.mark.parametrize(
    "error",
    [
        api_error(openai.AuthenticationError, 401),
        api_error(openai.PermissionDeniedError, 403),
        api_error(openai.NotFoundError, 404),  # OPENAI_MODEL names a model this key can't use
        api_error(openai.BadRequestError, 400, body={"code": "model_not_found", "param": "model"}),  # typo in OPENAI_MODEL
        # OPENAI_MODEL names a model without reasoning, so it rejects reasoning.effort
        api_error(openai.BadRequestError, 400, body={"code": "unsupported_parameter", "param": "reasoning.effort"}),
        openai.OpenAIError("The api_key client option must be set"),  # no OPENAI_API_KEY at all
    ],
)
def test_configuration_problems_fail_as_misconfigured(job, monkeypatch, error):
    calls = []

    def misconfigured(*args):
        calls.append(1)
        raise error

    monkeypatch.setattr(tasks, "extract_syllabus", misconfigured)
    job = run(job)
    assert (job.status, job.error, len(calls)) == (IngestionJob.Status.FAILED, tasks.MISCONFIGURED, 1)


def test_unsupported_file_never_calls_the_model(job, monkeypatch):
    job.file.save("photo.heic", SimpleUploadedFile("photo.heic", b"\x00\x00\x00\x18ftypheic"), save=True)
    monkeypatch.setattr(tasks, "extract_syllabus", lambda *a: pytest.fail("the model must not be called"))
    job = run(job)
    assert job.status == IngestionJob.Status.FAILED and "PDF, Word" in job.error


@pytest.mark.parametrize(
    "status", [IngestionJob.Status.READY, IngestionJob.Status.APPLIED, IngestionJob.Status.DISCARDED, IngestionJob.Status.FAILED]
)
def test_finished_jobs_are_left_alone(job, monkeypatch, status):
    IngestionJob.objects.filter(pk=job.pk).update(status=status)
    monkeypatch.setattr(tasks, "extract_syllabus", lambda *a: pytest.fail("must not run"))
    assert run(job).status == status


def test_discard_during_extraction_wins(job, monkeypatch):
    def slow_extract(*args):
        IngestionJob.objects.filter(pk=job.pk).update(status=IngestionJob.Status.DISCARDED)
        return cse311(), fake_response()

    monkeypatch.setattr(tasks, "extract_syllabus", slow_extract)
    assert run(job).status == IngestionJob.Status.DISCARDED


def test_unexpected_error_fails_the_job_and_is_raised(job, monkeypatch):
    def crash(*args):
        raise KeyError("surprise")

    monkeypatch.setattr(tasks, "extract_syllabus", crash)
    with pytest.raises(KeyError):
        tasks.run_syllabus_extraction.apply(args=[job.pk])
    job.refresh_from_db()
    assert (job.status, job.error) == (IngestionJob.Status.FAILED, tasks.UNEXPECTED)


def test_backoff_doubles_and_caps():
    assert [tasks.backoff_seconds(n) for n in range(6)] == [30, 60, 120, 240, 480, 600]
