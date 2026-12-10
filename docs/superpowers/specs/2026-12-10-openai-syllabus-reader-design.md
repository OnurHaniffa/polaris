# Syllabus reader on OpenAI: design

*10 Dec 2026. Small change. Approved approach: swap Claude for OpenAI outright.*

## Intent

The AI syllabus reader (S5-03 to S6-03) is finished but has never read a real syllabus, because the team
has no Anthropic API key. Onur has an OpenAI key already in use on another project (Ivory AI). The reader
moves to OpenAI **permanently**, so it can run for real before the demo on 29–30 Dec.

## Goals

- One real read of the CSE 311 syllabus (`CSE 311 - Syllabus - Fall 2026.docx.pdf`) through the full
  pipeline, with the results compared by hand against the document, and the real cost of that read.
- Instructors see no difference: same upload page, same progress page, same error messages, same review
  screen, same apply step.
- All tests pass and CI is green. The tests must still catch broken code (checked by breaking it on purpose).

## Non-goals

- A setting to choose between Claude and OpenAI. Ruled out: about twice the code and tests to maintain
  for a provider we won't use.
- Changing the answer form (`schemas.py`), the checks (`validation.py`), the review screen or apply.
- The extraction eval set (S5-05, cut on 9 Dec).
- Deploying to Railway. That's a separate decision for Onur, and needs the key set there.

## Anti-goals

- The key ending up in git, in a PR, in chat or in a log. It goes only into the gitignored `.env`.
- Quietly draining Ivory AI's credit. Every job already records its tokens and cost, and each instructor
  is limited to 10 uploads a day. The real read's cost is reported before anything is deployed.

## Constraints

- OpenAI's official Python library, Responses API: `client.responses.parse(..., text_format=SyllabusExtraction)`.
  PDFs go in as `input_file` (base64), photos as `input_image` (base64), Word files as text (already
  converted by `files.prepare_document`).
- Our answer form already fits OpenAI's strict mode: every field required, no extra fields, nulls allowed
  explicitly. To be confirmed by the first real call.
- Every change goes through a PR into `develop` with green CI. No AI attribution in commits or PR bodies.

## Approaches

| Approach | Trade-off | Decision |
|---|---|---|
| Swap Claude for OpenAI outright | Smallest code, one provider to test. Loses the Claude version, which we weren't going to use | **Picked by Onur** (permanent choice) |
| Both providers behind a setting | Can flip back to Claude later. About twice the code and tests, and dead code until then | Ruled out |

## What changes

| Where | Change |
|---|---|
| `apps/ingestion/extraction.py` | OpenAI client (built on first use, so tests never need a key); content parts for PDF, image and text; one `responses.parse` call; price table for OpenAI models |
| `apps/ingestion/tasks.py` | OpenAI error types, keeping the same five messages (see below) |
| `config/settings/base.py`, `.env.example` | `ANTHROPIC_MODEL` → `OPENAI_MODEL`; the key is `OPENAI_API_KEY` |
| `pyproject.toml`, `uv.lock` | Add `openai`, remove `anthropic` |
| Tests (`test_tasks.py`, `test_cost.py`, plus one new test of the call itself with a fake client) | OpenAI errors and responses instead of Anthropic ones |
| Docstrings that say "Claude" | Say "the model" or "OpenAI" |
| `prompts.py` | Wording unchanged unless the real read shows a problem; `PROMPT_VERSION` bumped because the model changed |
| Spec §7 and §15.13, README, the §0.1 status block | Say OpenAI, and note the switch on 10 Dec and why |

The checkpoint deck and report (12 Nov) say Claude. They stay as they are: they were true when presented.

**Errors, mapped so the instructor sees the same messages:**

| What happens | Message |
|---|---|
| Rate limit, server error, timeout, connection lost | Retried up to 4 times, then "The AI service is unavailable right now…" |
| Bad or missing key, no access to the model | "Syllabus reading isn't configured on this server…" |
| Request rejected as invalid (e.g. a broken file) | "The file could not be read…" |
| Document too long for the model | "This document is too large to read in one go…" |
| Model refuses, or stops because the answer ran out of room | The existing refusal and "too long" messages |

## My calls (Onur can override)

- **Model (Onur, 10 Dec: "go for the older cheaper models"):** `gpt-5-mini`, $0.25 in / $2 out per million
  tokens. It's an older model, but it still reasons, reads PDFs and images, and supports strict structured
  output. A syllabus read should cost a few cents. If the real read is poor, the fallback is a
  bigger model through `OPENAI_MODEL`, no code change. `gpt-4o-mini` (what Ivory AI uses) is cheaper still
  but doesn't reason, and matching outcomes to POs is judgment.
- **Reasoning effort:** "medium" (OpenAI's default), to keep the cost down; raise it only if the real read
  shows weak PO suggestions.
- **Prices** in the cost table are taken from OpenAI's pricing page on the day of building, not from memory.

## Left to the builder

The answer length limit, the exact way a refusal shows up in OpenAI's response, how a "too long" error is
told apart from other invalid requests, and the shape of the fake client in tests.

## How we'll know it worked

1. Full test suite green locally and in CI; each changed piece broken on purpose at least once to prove
   the tests notice.
2. One real read of the CSE 311 syllabus, run through the actual background task with a scratch database.
   Reported to Onur: LOs, assessments and weights found vs. the document, PO suggestions and their
   reasons, tokens, cost, and how long it took.
