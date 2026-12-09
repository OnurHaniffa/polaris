"""One call to Claude that turns a syllabus into a SyllabusExtraction (spec §7.5).

Model from settings.ANTHROPIC_MODEL (claude-opus-5-5 by default). Thinking is always on for that
model; effort "high" because mapping outcomes to POs is judgment, not just copying. Refusal
fallback is on: if a safety classifier declines a syllabus by mistake, the API retries it on a
fallback model inside the same call instead of failing."""

from __future__ import annotations

import base64
from decimal import Decimal
from functools import cache
from pathlib import Path

import anthropic
from django.conf import settings

from .prompts import SYSTEM_PROMPT, build_instruction
from .schemas import SyllabusExtraction

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ExtractionError(Exception):
    """Non-retryable: shown to the instructor as a friendly message."""


@cache
def _client() -> anthropic.Anthropic:
    # Built on first use, not at import, so tests and CI never need an API key.
    # The SDK retries 429/5xx/connection errors twice itself; the Celery task retries longer outages.
    return anthropic.Anthropic(timeout=300.0, max_retries=2)


def _content_blocks(path: Path, media_type: str, po_list_text: str) -> list[dict]:
    data = path.read_bytes()
    if media_type == "application/pdf":
        doc = {
            "type": "document",
            "source": {"type": "base64", "media_type": "application/pdf", "data": base64.standard_b64encode(data).decode()},
        }
    elif media_type in {"image/png", "image/jpeg", "image/webp"}:
        doc = {
            "type": "image",
            "source": {"type": "base64", "media_type": media_type, "data": base64.standard_b64encode(data).decode()},
        }
    else:  # a DOCX, already converted to text by files.prepare_document
        doc = {"type": "text", "text": f"<syllabus>\n{data.decode('utf-8')}\n</syllabus>"}
    return [doc, {"type": "text", "text": build_instruction(po_list_text)}]


def extract_syllabus(path: Path, media_type: str, po_list_text: str):
    """Returns (SyllabusExtraction, response). Raises ExtractionError for outcomes a retry won't fix."""
    response = _client().beta.messages.parse(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=16000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": _content_blocks(path, media_type, po_list_text)}],
        output_format=SyllabusExtraction,  # the SDK turns it into output_config.format, next to effort
        output_config={"effort": "high"},
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        raise ExtractionError("The document could not be processed. Please set up the course manually.")
    if response.stop_reason == "max_tokens":
        raise ExtractionError("This document is too long to read in one pass. Upload only the syllabus pages.")
    return response.parsed_output, response


MILLION = Decimal(1_000_000)
# USD per million tokens (input, output), spec §7.7. Thinking tokens are billed as output.
PRICES_PER_MILLION = {
    "claude-opus-5-5": (Decimal("4"), Decimal("20")),
    "claude-sonnet-5-5": (Decimal("2"), Decimal("10")),
}


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    """What one call cost. `model` is the model that actually answered (with refusal fallback on,
    that can differ from the one we asked for). Unknown model -> 0, and the eval report shows it."""
    for name, (per_input, per_output) in PRICES_PER_MILLION.items():
        if model.startswith(name):
            total = (per_input * input_tokens + per_output * output_tokens) / MILLION
            return total.quantize(Decimal("0.0001"))
    return Decimal("0")
