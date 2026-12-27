"""The syllabus extraction job (spec §7.2, §7.5). Runs in the Celery
worker. Every way it can end leaves the job in READY or FAILED with a message a person can act on."""

import logging
import tempfile
from pathlib import Path

import httpx
import openai
from celery import shared_task
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils import timezone

from .extraction import ExtractionError, cost_usd, extract_syllabus
from .files import UnsupportedFile, prepare_document
from .models import IngestionJob
from .obs import fetch_obs_page, html_to_text
from .prompts import PROMPT_VERSION, format_po_list
from .validation import validate_and_derive

log = logging.getLogger(__name__)

# Worth waiting for: rate limits, server errors (any 5xx), network trouble. (APITimeoutError is a
# subclass of APIConnectionError, so it's included.) Everything else is final on the first try.
RETRYABLE = (openai.RateLimitError, openai.InternalServerError, openai.APIConnectionError)

# The key is wrong or missing, or OPENAI_MODEL names a model this key can't use. Retrying won't help.
MISCONFIGURED_ERRORS = (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError)
# A 400 that is about our settings, not the file: OPENAI_MODEL is misspelled (the Responses API can answer
# 400 instead of 404), or names a model that doesn't accept our parameters (e.g. reasoning effort).
MISCONFIGURED_CODES = {"model_not_found", "unsupported_parameter", "unsupported_value"}
MAX_RETRIES = 4

UNAVAILABLE = "The AI service is unavailable right now. Try again later or set up the course manually."
BAD_FILE = "The file could not be read. Is it a valid PDF, Word file or image?"
TOO_LARGE = "This document is too large to read in one go. Upload only the syllabus pages."
MISCONFIGURED = "Syllabus reading isn't configured on this server. Set up the course manually and tell the team."
UNEXPECTED = "Something went wrong while reading the file. Set up the course manually, or try again later."

ACTIVE = (IngestionJob.Status.PENDING, IngestionJob.Status.PROCESSING)


def backoff_seconds(retries: int) -> int:
    """30 s, 60 s, 120 s, 240 s… capped at 10 minutes."""
    return min(30 * 2**retries, 600)


def _update_if_active(job: IngestionJob, **fields) -> bool:
    """Write only if the job is still pending/processing. If the instructor pressed Discard while
    the model was reading, the late result must not resurrect the job. Returns True if written."""
    fields["updated_at"] = timezone.now()
    written = IngestionJob.objects.filter(pk=job.pk, status__in=ACTIVE).update(**fields)
    return bool(written)


def mark_failed(job: IngestionJob, message: str, *, detail: str = "") -> None:
    if detail:
        log.warning("Ingestion job %s failed: %s | %s", job.pk, message, detail)
    _update_if_active(
        job, status=IngestionJob.Status.FAILED, error=message, result={"prompt_version": PROMPT_VERSION, "detail": detail[:4000]}
    )


def record_usage(job: IngestionJob, response) -> None:
    usage = response.usage
    model = response.model or ""
    _update_if_active(
        job,
        model=model[:40],
        request_id=(getattr(response, "_request_id", None) or "")[:64],
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cost_usd=cost_usd(model, usage.input_tokens, usage.output_tokens),
    )


def save_ready(job: IngestionJob, extraction, draft) -> None:
    _update_if_active(
        job,
        status=IngestionJob.Status.READY,
        error="",
        warnings=draft.warnings,
        result={
            "prompt_version": PROMPT_VERSION,
            "extraction": extraction.model_dump(mode="json"),  # raw model output, kept for debugging and evals
            "draft": draft.to_json(),  # what the review screen edits (S6-02)
        },
    )


@shared_task(bind=True, max_retries=MAX_RETRIES)
def run_syllabus_extraction(self, job_id: int) -> None:
    job = IngestionJob.objects.select_related("offering__course__program").get(pk=job_id)
    if job.status not in ACTIVE:
        return  # idempotent: done, failed or discarded already
    _update_if_active(job, status=IngestionJob.Status.PROCESSING)

    try:
        with tempfile.TemporaryDirectory() as workdir:
            document = prepare_document(Path(job.file.path), Path(workdir))
            extraction, response = extract_syllabus(document.path, document.media_type, format_po_list(job.offering))
        record_usage(job, response)  # before validation: a rejected file still cost tokens
        draft = validate_and_derive(extraction, job.offering)
    except (ExtractionError, UnsupportedFile) as exc:
        mark_failed(job, str(exc))
        return
    except openai.BadRequestError as exc:
        if exc.code == "context_length_exceeded":
            message = TOO_LARGE
        elif exc.code in MISCONFIGURED_CODES or exc.param == "model":
            message = MISCONFIGURED
        else:
            message = BAD_FILE
        mark_failed(job, message, detail=str(exc))
        return
    except MISCONFIGURED_ERRORS as exc:
        mark_failed(job, MISCONFIGURED, detail=str(exc))
        return
    except RETRYABLE as exc:
        if self.request.retries >= self.max_retries:
            mark_failed(job, UNAVAILABLE, detail=repr(exc))
            return
        log.info(
            "Ingestion job %s: %r, retry %s in %ss", job.pk, exc, self.request.retries + 1, backoff_seconds(self.request.retries)
        )
        raise self.retry(exc=exc, countdown=backoff_seconds(self.request.retries)) from exc
    except openai.OpenAIError as exc:
        if isinstance(exc, openai.APIError):  # an API answer we don't expect (409, 422…): a real bug
            mark_failed(job, UNEXPECTED, detail=repr(exc))
            raise
        mark_failed(job, MISCONFIGURED, detail=str(exc))  # raised before any request: no OPENAI_API_KEY
        return
    except Exception as exc:
        mark_failed(job, UNEXPECTED, detail=repr(exc))
        raise  # still logged by Celery
    save_ready(job, extraction, draft)


OBS_UNREACHABLE = "OBS could not be reached. Try again later or upload the syllabus file."
OBS_TOO_SHORT = "That OBS page has almost no text. Is it the course detail page?"


@shared_task(bind=True, max_retries=3)
def run_obs_import(self, job_id: int):
    """Fetch the OBS course page, save its text as the job's file, then queue the normal extraction.
    Like the extraction, every way it ends leaves the job FAILED or handed on, and a Discard pressed
    meanwhile wins (mark_failed only writes to an active job)."""
    job = IngestionJob.objects.get(pk=job_id)
    if job.status != IngestionJob.Status.PENDING:
        return
    try:
        text = html_to_text(fetch_obs_page(job.source_url))
    except ValidationError as exc:
        mark_failed(job, " ".join(exc.messages))
        return
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        mark_failed(job, f"OBS answered with error {status}. Check the link or upload the syllabus file.")
        return
    except httpx.TransportError as exc:  # timeout, refused connection, DNS
        if self.request.retries >= self.max_retries:
            mark_failed(job, OBS_UNREACHABLE, detail=repr(exc))
            return
        raise self.retry(exc=exc, countdown=15 * 2**self.request.retries) from exc
    except Exception as exc:
        mark_failed(job, UNEXPECTED, detail=repr(exc))
        raise  # still logged by Celery
    if len(text) < 300:
        mark_failed(job, OBS_TOO_SHORT)
        return
    job.file.save(f"obs-{job.pk}.txt", ContentFile(text.encode("utf-8")), save=False)
    job.save(update_fields=["file", "updated_at"])
    # Queued, not called inline: as its own task the extraction keeps its retries and failure messages.
    run_syllabus_extraction.delay(job.pk)
