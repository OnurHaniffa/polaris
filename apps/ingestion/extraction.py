"""One call to OpenAI that turns a syllabus into a SyllabusExtraction (spec §7.5).

Model from settings.OPENAI_MODEL (gpt-5.4-mini by default since gpt-5-mini was retired on 21 Dec: cheap,
and it still reasons, which matters
because mapping outcomes to POs is judgment, not just copying). Reasoning effort "medium" keeps the
cost down; raise it only if the PO suggestions turn out weak. Strict structured output: the model can
only answer in the shape of SyllabusExtraction."""

from __future__ import annotations

import base64
from decimal import Decimal
from functools import cache
from pathlib import Path

import openai
from django.conf import settings
from pydantic import ValidationError

from .prompts import SYSTEM_PROMPT, build_instruction
from .schemas import SyllabusExtraction

# Reasoning tokens count against this too, so it's well above the ~5k tokens a syllabus answer needs.
# Only tokens actually used are billed.
MAX_OUTPUT_TOKENS = 32000

REFUSED = "The document could not be processed. Please set up the course manually."
TOO_LONG = "This document is too long to read in one pass. Upload only the syllabus pages."


class ExtractionError(Exception):
    """Non-retryable: shown to the instructor as a friendly message."""


@cache
def _client() -> openai.OpenAI:
    # Built on first use, not at import, so tests and CI never need an API key. Without a key this
    # raises openai.OpenAIError, which the task reports as "not configured".
    # The SDK retries 429/5xx/connection errors twice itself; the Celery task retries longer outages.
    return openai.OpenAI(timeout=300.0, max_retries=2)


def _data_url(path: Path, media_type: str) -> str:
    return f"data:{media_type};base64,{base64.b64encode(path.read_bytes()).decode()}"


def _input_content(path: Path, media_type: str, po_list_text: str) -> list[dict]:
    if media_type == "application/pdf":
        doc = {"type": "input_file", "filename": path.name, "file_data": _data_url(path, media_type)}
    elif media_type in {"image/png", "image/jpeg", "image/webp"}:
        doc = {"type": "input_image", "image_url": _data_url(path, media_type)}
    else:  # a DOCX, already converted to text by files.prepare_document
        doc = {"type": "input_text", "text": f"<syllabus>\n{path.read_text(encoding='utf-8')}\n</syllabus>"}
    return [doc, {"type": "input_text", "text": build_instruction(po_list_text)}]


def extract_syllabus(path: Path, media_type: str, po_list_text: str):
    """Returns (SyllabusExtraction, response). Raises ExtractionError for outcomes a retry won't fix."""
    try:
        response = _client().responses.parse(
            model=settings.OPENAI_MODEL,
            instructions=SYSTEM_PROMPT,
            input=[{"role": "user", "content": _input_content(path, media_type, po_list_text)}],
            text_format=SyllabusExtraction,
            reasoning={"effort": "medium"},
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
    except ValidationError as exc:
        # Strict output always matches the schema, so invalid JSON means the answer was cut off.
        raise ExtractionError(TOO_LONG) from exc
    # Status first: a reasoning model can spend the whole budget thinking and return no text at all.
    if response.status == "incomplete":
        reason = getattr(response.incomplete_details, "reason", None)
        raise ExtractionError(TOO_LONG if reason == "max_output_tokens" else REFUSED)
    if response.output_parsed is None:  # the model refused
        raise ExtractionError(REFUSED)
    return response.output_parsed, response


MILLION = Decimal(1_000_000)
# USD per million tokens (input, output), from OpenAI's pricing page on 10 Dec 2026.
# Reasoning tokens are billed as output.
PRICES_PER_MILLION = {
    "gpt-5.4-mini": (Decimal("0.75"), Decimal("4.50")),  # default since 21 Dec
    "gpt-5-mini": (Decimal("0.25"), Decimal("2")),  # retired; kept so older jobs still show a cost
}


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    """What one call cost. `model` is the model name the API reports back (a dated snapshot such as
    gpt-5-mini-2025-08-07, so names match by prefix). Unknown model -> 0, rather than crashing."""
    for name, (per_input, per_output) in PRICES_PER_MILLION.items():
        if model.startswith(name):
            total = (per_input * input_tokens + per_output * output_tokens) / MILLION
            return total.quantize(Decimal("0.0001"))
    return Decimal("0")
