"""The OpenAI call itself, with a fake client: what we send, and how each kind of answer is handled."""

import base64
import os
from types import SimpleNamespace

import pytest
from django.conf import settings
from pydantic import ValidationError

from apps.ingestion import extraction
from apps.ingestion.extraction import REFUSED, TOO_LONG, ExtractionError, extract_syllabus
from apps.ingestion.prompts import SYSTEM_PROMPT, build_instruction
from apps.ingestion.schemas import SyllabusExtraction

PO_LIST = "PO 1: Engineering knowledge"


def an_extraction() -> SyllabusExtraction:
    return SyllabusExtraction(
        is_course_syllabus=True,
        course_code="CSE 311",
        course_title="Software Engineering",
        credits=3,
        ects=6,
        language="English",
        learning_outcomes=[],
        assessments=[],
        course_po_contributions=[],
        lo_po_links=[],
        warnings=[],
    )


def response(*, parsed=None, status="completed", reason=None):
    return SimpleNamespace(
        output_parsed=parsed,
        status=status,
        incomplete_details=SimpleNamespace(reason=reason) if reason else None,
        model="gpt-5-mini-2025-08-07",
        usage=SimpleNamespace(input_tokens=10, output_tokens=5),
    )


@pytest.fixture
def fake_openai(monkeypatch):
    """Replaces the client. `calls` holds the kwargs of each request; set `answer` to what comes back
    (a response, or an exception to raise)."""
    state = SimpleNamespace(calls=[], answer=response(parsed=an_extraction()))

    def parse(**kwargs):
        state.calls.append(kwargs)
        if isinstance(state.answer, Exception):
            raise state.answer
        return state.answer

    monkeypatch.setattr(extraction, "_client", lambda: SimpleNamespace(responses=SimpleNamespace(parse=parse)))
    return state


def content_of(call) -> list[dict]:
    [message] = call["input"]
    assert message["role"] == "user"
    return message["content"]


def test_pdf_is_sent_as_input_file(tmp_path, fake_openai):
    pdf = tmp_path / "syllabus.pdf"
    pdf.write_bytes(b"%PDF-1.7 fake")
    extract_syllabus(pdf, "application/pdf", PO_LIST)

    [call] = fake_openai.calls
    assert call["model"] == settings.OPENAI_MODEL
    assert call["instructions"] == SYSTEM_PROMPT
    assert call["text_format"] is SyllabusExtraction
    assert call["reasoning"] == {"effort": "medium"}
    first, last = content_of(call)
    assert first == {
        "type": "input_file",
        "filename": "syllabus.pdf",
        "file_data": "data:application/pdf;base64," + base64.b64encode(b"%PDF-1.7 fake").decode(),
    }
    assert last == {"type": "input_text", "text": build_instruction(PO_LIST)}


def test_image_is_sent_as_input_image(tmp_path, fake_openai):
    photo = tmp_path / "page.png"
    photo.write_bytes(b"\x89PNG fake")
    extract_syllabus(photo, "image/png", PO_LIST)

    first = content_of(fake_openai.calls[0])[0]
    assert first == {"type": "input_image", "image_url": "data:image/png;base64," + base64.b64encode(b"\x89PNG fake").decode()}


def test_docx_text_is_sent_as_input_text(tmp_path, fake_openai):
    text = tmp_path / "syllabus.txt"
    text.write_text("Course: CSE 311", encoding="utf-8")
    extract_syllabus(text, "text/plain", PO_LIST)

    first = content_of(fake_openai.calls[0])[0]
    assert first == {"type": "input_text", "text": "<syllabus>\nCourse: CSE 311\n</syllabus>"}


def test_parsed_answer_is_returned_with_the_response(tmp_path, fake_openai):
    pdf = tmp_path / "s.pdf"
    pdf.write_bytes(b"%PDF")
    parsed, raw = extract_syllabus(pdf, "application/pdf", PO_LIST)
    assert parsed == an_extraction()
    assert raw is fake_openai.answer


def test_refusal_raises(tmp_path, fake_openai):
    fake_openai.answer = response(parsed=None)
    pdf = tmp_path / "s.pdf"
    pdf.write_bytes(b"%PDF")
    with pytest.raises(ExtractionError, match=REFUSED):
        extract_syllabus(pdf, "application/pdf", PO_LIST)


@pytest.mark.parametrize(("reason", "message"), [("max_output_tokens", TOO_LONG), ("content_filter", REFUSED)])
def test_incomplete_answer_raises(tmp_path, fake_openai, reason, message):
    # Checked before output_parsed: a reasoning model can spend the whole budget thinking and return no text.
    fake_openai.answer = response(parsed=None, status="incomplete", reason=reason)
    pdf = tmp_path / "s.pdf"
    pdf.write_bytes(b"%PDF")
    with pytest.raises(ExtractionError, match=message):
        extract_syllabus(pdf, "application/pdf", PO_LIST)


def test_answer_cut_off_mid_json_raises_too_long(tmp_path, fake_openai):
    # The SDK parses before we see `status`, so a truncated answer surfaces as a ValidationError.
    try:
        SyllabusExtraction.model_validate_json('{"is_course_syllabus": tr')
    except ValidationError as exc:
        fake_openai.answer = exc
    pdf = tmp_path / "s.pdf"
    pdf.write_bytes(b"%PDF")
    with pytest.raises(ExtractionError, match=TOO_LONG):
        extract_syllabus(pdf, "application/pdf", PO_LIST)


def test_tests_never_carry_a_real_key():
    # pytest-env sets this before Django reads .env (which only fills unset variables), so a test that
    # forgets to fake the client fails with an authentication error instead of spending money.
    assert os.environ.get("OPENAI_API_KEY") == "test-invalid"
