# POlaris v0.11.0: pre-demo code audit

Scope: `~/dev/polaris` at `e21c4d1` (origin/main, v0.11.0). Read-only. No repo files edited.

**Baseline:** `uv run pytest -q -x` against an isolated DB (`polaris_codereview`): **1835 passed, 35 deselected** (e2e/screens), 156 s. Log: `final-review/unit.log`.

**How I verified things.** "Read" means I traced the code path by hand. "Reproduced" means I wrote a throwaway pytest file in `final-review/probes/` that builds a small world with the project's own factories (`apps/core/tests/factories.py`), drives the real view or service (Django test client, logged in as the relevant role), and prints what comes back. The probes run against the isolated test DB and never touch the repo. Where a probe needed the materialized views (the snapshot path production uses), it ran with `transaction=True` and `USE_SCORE_SNAPSHOTS=True`, the production default.

**Summary:** 0 Critical, 2 Important, 7 Minor, 4 Unverified. The score math itself is sound: no wrong PO number found on any path the student, instructor or head pages use.

---

## Critical

None found.

---

## Important

### I1. The attainment drill-down ignores the dashboard filters, so its student list can disagree with the cell you clicked
- **Where:** `apps/reports/views.py:94-103` (`attainment_students`), the link at `apps/reports/templates/reports/department.html:246`
- **What happens:** The dashboard reads its filters with `DashboardFilterForm` (term_from, term_to, cohort, closed_only). Each attainment cell links to `/department/attainment/<po>/?by=…&key=…`, and those are the only parameters it passes. The drill-down view rebuilds its term list with the older `_selected_terms()` / `DepartmentFilterForm` (`term`, `include_open`). It falls back to "every term up to the latest closed term" and never passes `cohort` to `attainment_students_for`.
- **Failure scenarios (both reproduced, `probes/test_probe_drilldown.py`):**
  1. The head filters to cohort 2023 (the matrix switches to by-term columns). The 2026S cell reads 1 scored, 1 attaining (100 %). Clicking it lists **2 students** (Ali from 2023 and Berk from 2024), including one below the threshold.
  2. The head unticks "Closed terms only" so the matrix includes the open term. The 2024 cohort cell reads 2 scored, 1 attaining (50 %). Clicking it lists **only Berk**: Can, whose only evidence is from the open term, is missing.
- **Why it matters for the demo:** "Click a cell → student list" is a scripted step (spec T1.6). With the default filters the two lists agree, but they stop agreeing as soon as someone changes a filter.
- **Fix:** Build the link from `filters.to_params()` plus `by`/`key` (e.g. `{% query_transform %}` with the dashboard's params). In the view, parse `DashboardFilterForm(request.GET, program=program).filters()` and call `attainment_students_for(program, po=po, by=by, key=key, terms=filters.terms, cohort=filters.cohort)`. Then delete `_selected_terms` and `DepartmentFilterForm` if nothing else uses them. Add a test: the drill-down row count equals the cell's `scored`, both with a cohort filter and with open terms included.

### I2. Opening a planned term empties the department summary for that term until someone runs `rebuild_scores`
- **Where:** `apps/catalog/services.py:73` (`set_term_status`: no refresh scheduled), `apps/scoring/snapshots.py:95` (per-term rows are written only for terms that are not planned *at snapshot time*), `apps/scoring/aggregates.py:169` (the summary reads those rows whenever snapshots are on and open terms are included)
- **What happens:** `StudentPOScore` rows with scope `term` exist only for terms that were open or closed when each student was last snapshotted. If a term goes from planned to open, no snapshot is recomputed: `set_term_status` doesn't call `schedule_refresh`, and there is no nightly rebuild (see M3). The new term therefore has zero per-term rows. With "Closed terms only" unticked and *To term* set to the new term, `program_po_summary` reads the materialized view for that term and gets nothing back.
- **Reproduced** (`probes/test_probe_snapshot_term.py`, snapshots on): `small_department()` with a planned 2026F. After snapshots and a view refresh, the closed term shows PO 1 with n=3 and mean 58.3. After `set_term_status(…, OPEN)` the snapshot path returns **n=0, mean None for every PO**, while the live path still returns n=3 and 58.3. On the page, the per-PO table and the KPI strip (average score, attainment rate) show "no evidence" for everything. The attainment matrix below them, which is computed live, still shows numbers.
- **Demo risk:** Only if someone opens a term during the demo and then looks at the dashboard with open terms included. Closing a term is safe: an open term already has its rows.
- **Fix (pick one):**
  - (a) In `set_term_status`, after commit, queue a full rebuild (`rebuild_scores` logic as a Celery task) when the transition is planned → open.
  - (b) In `program_po_summary`, use the snapshot path only when per-term rows exist for `up_to_term`, and otherwise fall back to the live path (it is fast: 0.2–0.4 s on the full seed).
  - (c) Before the demo, run `railway ssh … python manage.py rebuild_scores` after any term change.

---

## Minor

### M1. A score shown as the threshold can carry a "below threshold" badge
- **Where:** `apps/reports/selectors.py:166` (and the same `>=` in `aggregates.py:203, 462, 482` and in the SQL in `mv_po_attainment`)
- **What happens:** Attainment compares the *unrounded* Decimal with the threshold. The page prints the score rounded half-up to one decimal. A PO score of 59.95–59.999 therefore renders as "↓ 60.0, below threshold" next to a "Threshold 60.0" chip. This is consistent with P7 and P11 taken literally (round only for display; attain when score ≥ threshold), but it looks like a bug to anyone watching.
- **Verified:** by reading. I checked the full demo seed (`probes/test_probe_seed_edges.py`) and **no seeded student hits this band**. It can only appear if grades are typed live.
- **Fix:** Decide on one rule and write it into P11. Either compare `display(score) >= threshold`, or keep the current rule and add a test that pins it, so a grader's question has a documented answer.

### M2. Grade upload: deleting an assessment between "Match columns" and "Confirm" gives a 500
- **Where:** `apps/grading/upload.py:476` (`ctx.assessments[assessment_id]`, reached from `apply_grade_upload`'s re-plan)
- **Reproduced** (`probes/test_probe_upload.py`): upload a CSV, save the mapping, delete one of the mapped (draft-only) assessments on the Setup tab, then press Confirm → **HTTP 500 (KeyError)**.
- **Fix:** In `plan()`, skip mapped columns whose assessment no longer exists and record a row/cell issue ("Assessment X was deleted; re-match columns"). Alternatively, `set_upload_mapping`/`apply_grade_upload` can raise a `ValidationError` that sends the user back to the map step.

### M3. The "nightly safety net" view refresh is not scheduled
- **Where:** `apps/scoring/tasks.py:22-24` (the docstring says "Nightly safety net (Celery beat)"), `config/settings/base.py:103-108` (`CELERY_BEAT_SCHEDULE` has only `delete-old-exports`)
- **Effect:** Anything that changes the views' inputs without a `schedule_refresh` stays stale indefinitely. Examples: changing `attainment_threshold` in `/admin/` (the view's `students_attaining` keeps the old threshold while the live matrix uses the new one), I2, and M4. Even if the task were scheduled, it only refreshes the views; it doesn't recompute `StudentPOScore`, so it wouldn't fix I2.
- **Fix:** Add the beat entry, and make the nightly job a full `snapshot_offering` loop (what `rebuild_scores` does), not just a view refresh.

### M4. Enrollment CSV import doesn't refresh snapshots
- **Where:** `apps/catalog/importers.py:309-363` (`apply_enrollment_import`). Compare with `services.enroll`/`drop`, which call `schedule_refresh`.
- **Effect:** A dropped student who is re-activated through the import (`reactivated += 1`) and already has published grades stays out of the snapshot-based dashboard numbers until something else touches that offering. New enrollments have no grades, so they aren't affected. Verified by reading.
- **Fix:** Call `schedule_refresh(offering.pk)` once inside `confirm_enrollment_import`'s transaction when anything was enrolled or reactivated.

### M5. `seed_demo` doesn't build the snapshots that the production dashboard reads
- **Where:** `apps/core/management/commands/seed_demo.py`. Production has `USE_SCORE_SNAPSHOTS=True` by default (`base.py:109`).
- **Effect:** After `seed_demo --reset` on Railway, the department summary and KPIs are empty until `rebuild_scores` runs. The deploy memory notes this as a manual step, so it isn't a code bug, but it is easy to forget in a last-minute re-seed. Verified: after seeding plus `rebuild_scores` in a probe, `rebuild_scores --check` reports `0 mismatches` (`probes/test_probe_timing.py`).
- **Fix:** Call `call_command("rebuild_scores")` at the end of `seed_demo`, or at least print a reminder.

### M6. An in-progress retake replaces a completed attempt on the student profile
- **Where:** `apps/scoring/loaders.py:17-30` (`_counted_enrollments`; with `include_open_terms=True` the latest enrollment wins, even if it is in an open term with few grades)
- **Spec tension:** D5 and P9 say "latest **completed** attempt counts". The build-guide rule S1-07 (and `test_retake_latest_attempt_counts`) says "latest offering by term start". The code follows S1-07. In the seed, the three weakest 2025 students retake CSE 101 in open 2026F with only Quiz and Midterm published, so their profile drops the full Fall 2025 attempt and uses the partial one. That is defensible, but a grader reading P9 may ask about it.
- **Fix:** Either reword P9/D5 to match the code ("latest attempt, including one in progress"), or keep the closed attempt until the retake's term closes.

### M7. Ask POlaris: answers that come back empty aren't counted toward the daily cap, and a 25 s call holds one of only two web workers
- **Where:** `apps/assistant/services.py:94` (an empty `output_text` raises before the `AssistantMessage` row that the 30/day limit counts), `scripts/start.sh:12` (`--workers 2`, sync)
- **Effect:** (a) Tokens spent on a reasoning-only reply are billed but not counted, so repeats can go past the intended cap. The cost exposure is small. (b) While one assistant question waits on OpenAI (up to 25 s), only one gunicorn worker serves everyone else. Two simultaneous questions during the demo make the whole site hang for up to 25 s.
- **Fix:** (a) Record a zero-answer row with its usage before raising. (b) Use `--workers 3` or `--threads 4` (gthread), which the memory headroom probably allows.

---

## Unverified (suspicions, not reproduced)

- **U1. Redis down → 500s after successful writes.** `schedule_refresh`, `enqueue_on_commit` and `request_export` all call `task.delay` from `transaction.on_commit` (not `robust=True`). If Redis is unreachable, publish, mapping saves, syllabus upload and exports should commit the data and then return a 500. I didn't reproduce this. Fix: `transaction.on_commit(..., robust=True)`, or wrap the `.delay` call and log.
- **U2. Stuck syllabus job on a hard timeout.** The OpenAI client allows 300 s × 3 attempts (SDK `max_retries=2`), which equals `CELERY_TASK_TIME_LIMIT` (900 s). A hard kill skips `mark_failed`, and the job could stay PROCESSING with the page polling forever. That needs three consecutive 300 s timeouts. Fix: set a `soft_time_limit` below the hard limit and handle `SoftTimeLimitExceeded` → `mark_failed`.
- **U3. Export and syllabus files on an ephemeral disk.** Files go to `MEDIA_ROOT` inside the container. If the Railway service has no volume, every redeploy deletes them. A "Download" on an export made before the redeploy would then 500 (`FileNotFoundError` in `export_status`). I couldn't check the Railway config (no Railway commands allowed).
- **U4. One worker, one queue.** Celery runs with `--concurrency 1`, and syllabus reads, exports and score refreshes share that one worker. While a syllabus is being read (often a minute or more), a just-published grade doesn't reach the snapshot dashboard and an export waits. This is inferred from the configuration, not measured.

---

## Checked and found sound

**Score math (priority 1)**
- `engine.py` implements P1–P12 exactly: Σ(w·s)/Σw, `None` (not 0) when the denominator is 0, missing grades skipped with coverage = present weight ÷ total weight, excused assessments removed together with their weight, raw ÷ max × 100 normalisation, no intermediate rounding, a single half-up display rounding (`display` and the `|score` filter). I recomputed Elif's slide by hand: LO1 86.0, LO2 82.857, PO1 84.95 → 85.0, PO2 82.9. These match the golden tests.
- Cross-course aggregation is flat over every LO→PO link, and the (offering, LO) keys can't collide. The tests pin this, along with Hypothesis properties (boundedness, scale invariance, order independence, coverage range).
- Loaders: only published grades from published assessments count; grades pointing at another offering's assessment are ignored; dropped enrollments are ignored; planned terms are excluded; P13 PO-set selection works per cohort.
- DB constraints back up the math: A→LO weight between 0 (exclusive) and 100, LO→PO weight 1–5, `max_score > 0`, score ≥ 0. The service refuses to lower `max_score` below existing grades.
- Class means and attainment rates are averages of per-student engine results, never pooled. `contribution_by_offering` shares add up to the PO score.
- The snapshot tables equal the live engine on the full demo seed: `rebuild_scores --check` reported 0 mismatches.

**Authorization (priority 2)**
- Every pk URL is scoped: offering views go through `require_offering_access` (404 if you can't view, 403 if the term is closed); child objects are fetched with `offering=offering`; grade-upload jobs are fetched by offering and kind; syllabus jobs go through `require_job_access`; department views scope by `head_program`; `department_student` checks `can_view_student`; student pages use `request.user`'s own enrollment; exports are fetched with `created_by=user`.
- HTMX partials (grade cell, validate cell, publish/unpublish modals, ingestion status, PO delete confirm, dashboard body) use the same decorators as their full pages.
- Role switch accepts only roles the user holds, and roles never grant access (memberships do).
- Closed-term writes are refused in services (`ensure_term_open` / `_lock_open_term` with row locks), not just hidden in templates.
- Ask POlaris checks `can_view_offering` for the posted `offering_id`. Its context reads only course setup and mapping sums: no grades, enrollments or users. Output is autoescaped (`linebreaksbr`, no `|safe`).

**Production settings and secrets (priority 3)**
- `prod.py` sets `DEBUG=False`, requires `SECRET_KEY` from the environment, and turns on SSL redirect, secure session and CSRF cookies, HSTS (1 h, subdomains), the proxy SSL header and `CSRF_TRUSTED_ORIGINS` from the environment.
- Media is not served publicly, and downloads go through a permission-checked `FileResponse`.
- Upload limits: grades 5 MB / 5000 rows, checked by extension and by magic bytes; syllabus 20 MB, type sniffed from magic bytes in both the form and the worker; class list 1 MB.
- Git history (`git log --all -p -G` for `sk-…`, `SECRET_KEY=`, `OPENAI_API_KEY=` and credentialed `postgres://`/`redis://` URLs): **no API key or production secret has ever been committed.** The only credential is the local Docker dev DB password, which is the same as the local `.env` one and appears in `.env.example`, the CI workflows (`ad1e227`, `940cc43`) and the redesign plan doc (`3e28c6c`). It only works against localhost and CI containers. `.env` is untracked.

**AI paths (priority 4)**
- The syllabus task handles every OpenAI error class: the 4 retryable types get backoff retries, misconfiguration and bad files fail at once with a message the user can act on, and any other exception marks the job FAILED and re-raises.
- A late result can't bring back a discarded job (`_update_if_active`). Usage is recorded before validation. The caps are 10 syllabi and 30 questions per user per day.
- The assistant has a 25 s timeout with no retries, and every failure shows a friendly message instead of a 500.
- Prompt injection from a syllabus can only shape a draft that a human reviews. Apply re-validates it (`check_draft`, form bounds, PO numbers from the active set). From the assistant, an injection can only reach that course's own setup text.

**Imports (priority 5)**
- Grade upload: duplicate student rows block both rows, unknown students are warned and skipped, and bad cells are listed with their spreadsheet reference. Apply re-plans against the live DB, locks the job (no double apply), writes drafts only, and runs in one transaction. Turkish decimal commas, cp1254 files, `;`/tab separators and XLSX all parse.
- Class-list import: duplicate numbers and emails are caught, email/number conflicts are caught, the preview is re-checked at confirm (`PreviewOutdated`), and the whole import runs in one transaction.

**Demo stability (priority 6)**
- On the full seed (120 students, 15 offerings, snapshots on), measured in `probes/test_probe_timing.py`: department dashboard 0.22–0.40 s (default, open terms included, cohort filter), course results 0.03 s, head view of a student 0.03 s, drill-down 0.12 s. Nothing comes near gunicorn's 30 s timeout.
