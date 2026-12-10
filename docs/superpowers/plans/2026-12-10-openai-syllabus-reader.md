# Syllabus reader on OpenAI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The syllabus reader calls OpenAI (`gpt-5-mini`) instead of Claude, with identical behaviour for instructors, then reads the real CSE 311 syllabus once.

**Architecture:** Only the call (`extraction.py`) and the error handling around it (`tasks.py`) change. `extract_syllabus()` keeps its signature and still returns `(SyllabusExtraction, response)`; the response object it returns must still offer `.model`, `._request_id` and `.usage.input_tokens / .output_tokens`, which `record_usage` already reads, so OpenAI's Responses object fits as is.

**Tech Stack:** Django 6.1, Celery, Pydantic, `openai` Python SDK (Responses API, `client.responses.parse`).

**Spec:** `docs/superpowers/specs/2026-12-10-openai-syllabus-reader-design.md`

## Global Constraints

- Model setting `OPENAI_MODEL`, default `gpt-5-mini`. Key read by the SDK from `OPENAI_API_KEY`. Neither the key nor any part of it is ever printed, committed or logged.
- Reasoning effort `"medium"`.
- Prices per million tokens: `gpt-5-mini` $0.25 input / $2 output (re-check on OpenAI's pricing page when building; output includes reasoning tokens).
- The five instructor messages in `tasks.py` (`UNAVAILABLE`, `BAD_FILE`, `TOO_LARGE`, `MISCONFIGURED`, `UNEXPECTED`) keep their exact wording.
- `schemas.py`, `validation.py`, views, templates: unchanged.
- `anthropic` is removed from dependencies; no file imports it afterwards.
- Commits and PR body carry no AI attribution. PR into `develop`, CI green before merge.

## Review Focus

1. **No key at all** (fresh clone, Railway without the variable): `OpenAI()` raises `openai.OpenAIError` at construction. Expected: job fails with `MISCONFIGURED`, not `UNEXPECTED`. Test in Task 2.
2. **Model name wrong or not available to the key** (404): expected `MISCONFIGURED`. Test in Task 2.
3. **Syllabus too long for the context window**: OpenAI returns 400 with code `context_length_exceeded`. Expected `TOO_LARGE`, not `BAD_FILE`. Test in Task 2.
4. **Model refuses** (`output_parsed is None`, a `refusal` content part): expected the existing refusal `ExtractionError`. Test in Task 1.
5. **Answer cut off** (`status == "incomplete"`, `incomplete_details.reason == "max_output_tokens"`): expected the existing "too long" `ExtractionError`; `content_filter` reason → refusal message. Test in Task 1.

---

### Task 1: OpenAI call in `extraction.py`

**Files:**
- Modify: `apps/ingestion/extraction.py` (whole module), `config/settings/base.py:117-118`, `.env.example:6-7`, `pyproject.toml`, `uv.lock`
- Create: `apps/ingestion/tests/test_extraction.py`
- Modify: `apps/ingestion/tests/test_cost.py`

**Interfaces:**
- Produces: `extract_syllabus(path: Path, media_type: str, po_list_text: str) -> tuple[SyllabusExtraction, Response]` (unchanged); `ExtractionError` (unchanged); `cost_usd(model: str, input_tokens: int, output_tokens: int) -> Decimal` (unchanged signature); `_client() -> openai.OpenAI` (cached, `timeout=300.0, max_retries=2`); `_input_content(path, media_type, po_list_text) -> list[dict]`; `PRICES_PER_MILLION = {"gpt-5-mini": (Decimal("0.25"), Decimal("2"))}`; `REFUSED` and `TOO_LONG` message constants holding today's two `ExtractionError` texts.

- [ ] **Step 1: Swap the dependency.** `uv remove anthropic && uv add "openai>=<current>"`. Settings: `OPENAI_MODEL = env("OPENAI_MODEL", default="gpt-5-mini")`, comment that `OPENAI_API_KEY` is read by the SDK. `.env.example`: `OPENAI_API_KEY=` and `OPENAI_MODEL=gpt-5-mini`.

- [ ] **Step 2: Write the failing tests** in `test_extraction.py`, with a fake client monkeypatched over `extraction._client` that records the kwargs passed to `responses.parse` and returns a `SimpleNamespace` response:
  - `test_pdf_is_sent_as_input_file`: kwargs `model == settings.OPENAI_MODEL`, `text_format is SyllabusExtraction`, `reasoning == {"effort": "medium"}`, `instructions == SYSTEM_PROMPT`; first content part `{"type": "input_file", "filename": "syllabus.pdf", "file_data": "data:application/pdf;base64,<b64>"}`; last part `{"type": "input_text", "text": build_instruction(po_list)}`.
  - `test_image_is_sent_as_input_image`: PNG → `{"type": "input_image", "image_url": "data:image/png;base64,<b64>"}`.
  - `test_docx_text_is_sent_as_input_text`: text wrapped in `<syllabus>…</syllabus>`.
  - `test_parsed_answer_is_returned`: returns `(response.output_parsed, response)`.
  - `test_refusal_raises` (`status="completed"`, `output_parsed=None`) → `ExtractionError(REFUSED)`.
  - `test_cut_off_answer_raises`: `status="incomplete"`, reason `max_output_tokens` → `ExtractionError(TOO_LONG)`; reason `content_filter` → `ExtractionError(REFUSED)`.
  - In `test_cost.py`: replace the Claude cases with `cost_usd("gpt-5-mini-2025-08-07", 1_000_000, 1_000_000) == Decimal("2.2500")` (dated snapshot names match by prefix) and unknown model → `Decimal("0")`.

- [ ] **Step 3: Run** `uv run pytest apps/ingestion/tests/test_extraction.py apps/ingestion/tests/test_cost.py -q`. Expected: FAIL (module still imports `anthropic`).

- [ ] **Step 4: Rewrite `extraction.py`.** One `responses.parse(model=..., instructions=SYSTEM_PROMPT, input=[{"role": "user", "content": _input_content(...)}], text_format=SyllabusExtraction, reasoning={"effort": "medium"}, max_output_tokens=16000)`. Check `status == "incomplete"` first (reason decides the message), then `output_parsed is None` → refusal. Module docstring says OpenAI, model from `settings.OPENAI_MODEL`, and why effort is medium.

- [ ] **Step 5: Run** the same command. Expected: PASS. Then break it on purpose twice (send PDF as `input_text`; skip the incomplete check), confirm a test fails each time, revert.

- [ ] **Step 6: Commit** `git commit -m "Syllabus reader: call OpenAI instead of Claude"`.

### Task 2: Error handling in `tasks.py`

**Files:**
- Modify: `apps/ingestion/tasks.py:8,20-28,103-124`, `apps/ingestion/tests/test_tasks.py`

**Interfaces:**
- Consumes: `extract_syllabus`, `ExtractionError` from Task 1.
- Produces: `RETRYABLE = (openai.RateLimitError, openai.InternalServerError, openai.APIConnectionError)` (`APITimeoutError` is a subclass of `APIConnectionError`).

- [ ] **Step 1: Update the tests.** `api_error()` helper builds `openai` errors with an `httpx` request/response to `https://api.openai.com/v1/responses` (the SDK's own `httpx` import, whatever the project uses). Retry parametrize: 429 `RateLimitError`, 500 `InternalServerError`, 503 `InternalServerError`, `APIConnectionError`, `APITimeoutError`. New tests:
  - `test_missing_key_fails_as_misconfigured`: `extract_syllabus` raises `openai.OpenAIError("api_key must be set")` → `job.error == MISCONFIGURED`.
  - `test_unknown_model_fails_as_misconfigured`: `NotFoundError` 404 → `MISCONFIGURED`.
  - `test_auth_error_fails_as_misconfigured`: 401 and 403 → `MISCONFIGURED`.
  - `test_context_too_long_fails_as_too_large`: `BadRequestError` 400 with body `{"error": {"code": "context_length_exceeded"}}` → `TOO_LARGE`, not retried.
  - `test_bad_request_is_not_retried` stays (400 without that code → `BAD_FILE`).
  - `fake_response()` default model `"gpt-5-mini-2025-08-07"`; `test_success_stores_draft_usage_and_cost` asserts `job.cost_usd` from the new price table.

- [ ] **Step 2: Run** `uv run pytest apps/ingestion/tests/test_tasks.py -q`. Expected: FAIL.

- [ ] **Step 3: Update `tasks.py`.** Catch order matters, because `openai.OpenAIError` is the base of every SDK error: `ExtractionError/UnsupportedFile` → `BadRequestError` (code `context_length_exceeded` → `TOO_LARGE`, else `BAD_FILE`) → `AuthenticationError, PermissionDeniedError, NotFoundError` → `MISCONFIGURED` → `RETRYABLE` → retry → bare `openai.OpenAIError` that is not an `APIError` (missing key) → `MISCONFIGURED` → `Exception` → `UNEXPECTED`. Comments say "the model", not "Claude".

- [ ] **Step 4: Run** the whole suite `uv run pytest -q -p no:cacheprovider` and `uv run ruff check . && uv run ruff format --check .`. Expected: all pass. Break it twice (drop `NotFoundError` from the misconfigured group; drop the `context_length_exceeded` check), confirm failures, revert.

- [ ] **Step 5: Commit** `git commit -m "Syllabus job: map OpenAI errors to the same messages"`.

### Task 3: Words and docs

**Files:**
- Modify: docstrings/comments naming Claude in `apps/ingestion/{prompts,files,validation,views,schemas}.py`; `PROMPT_VERSION` in `prompts.py` → `"2026-12-10.1"`; `README.md`; `POLARIS-PROJECT-SPEC.md` §0.1 status block (AI reader row), §7 intro, §15.13 (one paragraph: switched to OpenAI on 10 Dec because the team has an OpenAI key and no Anthropic key; Claude design kept in git history).

- [ ] **Step 1:** `grep -rniE "claude|anthropic" apps config README.md .env.example pyproject.toml` returns only deliberate history notes; no code imports `anthropic`.
- [ ] **Step 2:** Full suite and ruff green.
- [ ] **Step 3: Commit** `git commit -m "Docs: the syllabus reader now uses OpenAI"`.

### Task 4: One real read, then the PR

**Files:** none committed except a short results note `docs/spikes/2026-12-10-openai-syllabus-read.md`.

- [ ] **Step 1:** Copy the `OPENAI_API_KEY` line from `~/ivory-ai/.env` into `~/dev/polaris/.env` without printing it (`grep '^OPENAI_API_KEY=' … >> .env`, then check only that the name is present). Confirm `.env` is gitignored.
- [ ] **Step 2:** In a scratch database (`seed_demo`), create an `IngestionJob` for a CSE 311 offering with `CSE 311 - Syllabus - Fall 2026.docx.pdf` and run `run_syllabus_extraction` eagerly. Expected: status READY.
- [ ] **Step 3:** Compare by hand with the PDF: LOs (count and wording), assessments and course weights, any PO table found, AI PO suggestions and their reasons, warnings; plus model, tokens, cost, seconds. Write that into the results note.
- [ ] **Step 4:** Open the review page for that job in the browser and check it renders.
- [ ] **Step 5:** Commit the note, push, open the PR into `develop` (no attribution line), wait for CI, merge.
