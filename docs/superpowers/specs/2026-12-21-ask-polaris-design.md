# Ask POlaris (assistant chat): design

*21 Dec 2026. Small change, built as a feature-freeze exception agreed by Onur ("carry on", 21 Dec).*

## Intent

A chat panel that explains how POlaris works and suggests mapping changes, using the same OpenAI key and
model as the syllabus reader. It adds something memorable to the demo (29–30 Dec) without touching how
scores are calculated.

## Goals

- Instructors and the department head can open "Ask POlaris" from any page and ask questions in plain words.
- It explains the system (roles, setup, weights, publishing, how a PO score is calculated, coverage) from a
  fixed built-in guide, so it describes POlaris as it really works.
- On a course page it sees that offering's setup; for the head it sees the department coverage table.
  From that it suggests changes ("PO 9 is covered by one course only; LO 3 could link to it").

## Non-goals

- Students using it. (The spec's non-goal: "Chat with an AI about your grades".)
- Making changes itself. Suggestions only; the user edits the mapping as usual.
- Streaming answers, saved conversation threads, a history page.

## Anti-goals

- **Student data reaching the model.** The context has course setup and summed mapping weights only: no
  student names, numbers, grades or scores (decision D11 still holds). A test enforces this.
- A bug or a curious user spending the budget: a daily question limit per user.
- The key in git, logs or chat.

## Approaches

| Approach | Trade-off | Decision |
|---|---|---|
| Answer in the web request (HTMX post, wait for the reply) | Simple; one gunicorn worker busy for ~5–15 s per question; needs low reasoning effort to stay under gunicorn's 30 s timeout | **Picked (my call)**: fine for a demo-scale app |
| Background job + polling, like the syllabus reader | Robust to slow answers, but shares the single Celery worker with syllabus reads, and doubles the code | Ruled out for the freeze |
| Embed a third-party chat widget | No control over what data it sees | Ruled out (privacy) |

## Decided (my calls, Onur can override)

- Model `settings.OPENAI_MODEL` (`gpt-5.4-mini` since `gpt-5-mini` was retired on 21 Dec), reasoning effort `low`, client timeout 25 s, no SDK retries.
- 30 questions per user per 24 h. Each question and answer is stored (`AssistantMessage`) with tokens and
  cost, which is also what the limit counts.
- The last 6 messages of the same user on the same page context are sent back as history, so follow-ups work.
- Errors never show a stack trace: "isn't configured" (no key / no model access) or "unavailable right now".
- Visible only when the active role is instructor or head.

## How we'll know it worked

Tests (fake client) for what is sent, the privacy guarantee, the limit, errors and access rules; full suite and
CI green; one real question on production after the key is set.
