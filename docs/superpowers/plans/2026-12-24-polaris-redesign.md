# POlaris Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give POlaris a product-grade look (Storyblok/Instantly middle ground): a new token system and app frame on every page, and five rebuilt demo pages, without changing behaviour.

**Architecture:** Bootstrap 5.3 stays; `static/css/polaris.css` overrides Bootstrap's CSS variables and adds the frame and shared components. `templates/base.html` becomes a sidebar + app bar frame; each course page's existing `includes/offering_header.html` becomes a full-width white "page head" band that visually joins the app bar. Task 1 (frame, done first, inline) produces the shared classes; Tasks 2–6 (one page each) run in parallel in separate worktrees and only add page CSS files and edit their own templates; Task 7 sweeps every other page.

**Tech Stack:** Django 6.1 templates, Bootstrap 5.3.8, HTMX 2.0.11, Chart.js (vendored), Geist (Google Fonts), Bootstrap Icons 1.11.3 (jsDelivr), pytest + pytest-playwright.

**Spec:** `docs/superpowers/specs/2026-12-24-polaris-redesign-design.md` (approved 24 Dec with mockup https://claude.ai/artifact/2a53MtgJXquWvGSR5CawUS — read the spec's "visual system", "frame", "five pages" and "Builder check" sections; the mockup is the visual reference).

## Global Constraints

- No behaviour, URL, permission or calculation changes. Only `apps/reports/selectors.py` gains `department_kpis` (Task 2).
- Strings tests rely on stay exactly: "View as", "Department head", "My courses", "Ask POlaris", "Term closed: read-only", "Setup checklist", "Export PDF", "Export Excel", "Publish <assessment>", "Add outcome", "Add assessment", "Save" (in forms named "LO to PO weights" etc.), every existing `aria-label`, `id`, `name`, `hx-*` attribute.
- Student profile: rows whose accessible name starts with "<PO number> <short name>" (e.g. `^1 Knowledge`), the chart `img` named "Bar chart…", and PO links named by short name must still exist (e2e/test_golden_paths.py:138–146).
- Tokens (light / dark): canvas `#F4F6F9`/`#0E1218`, surface `#FFFFFF`/`#161B24`, line `#E2E6EC`/`#262E3B`, ink `#172033`/`#E6EAF1`, muted `#5A6478`/`#97A1B3`, action `#2E59E8`/`#7C9DFF`, ai `#7A5AF5`/`#B19CFF`, star `#F2A400`/`#F5B83A`. Semantic text shades must reach 4.5:1 on their background (e.g. attained text `#0B7A53` light / `#4ADE9F` dark, bar `#12B07A`; below `#B42329`/`#FF8A8F`; warn `#8A5A00`/`#F5C25A`).
- Font: Geist 400/500/600/700 via `https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600;700&display=swap`, fallback `ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif`; `tabular-nums` on numbers. Icons: `https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css`.
- Radius: panels 14px, controls 8px, chips/pills 999px. Shadows only on floating elements. Gradient (`#7A5AF5 → #4F6BF0`) only on AI entry points.
- Dark mode via the existing `data-bs-theme` attribute and `pl-theme` localStorage key (no new mechanism).
- Never colour alone: every state keeps an icon or a word. Visible keyboard focus. Student pages usable at 390px.
- PDF templates (`apps/reports/templates/reports/pdf/`) untouched.
- No new Python dependencies. Commits carry no AI attribution. PRs into `develop`, no mentions/assignments.
- Parallel worktrees must use their own database: `export DATABASE_URL=postgres://polaris:polaris@localhost:5432/polaris_<task-slug>` before running pytest (pytest-django then uses `test_polaris_<task-slug>`).

## Review Focus

1. A page that sets no page head (e.g. `accounts/login.html`, admin-ish lists) must still look right in the new frame — the login page in particular has no sidebar (anonymous user). Test in Task 1.
2. HTMX partial responses (grade cell save, Ask answer, job status polling) must not render the frame — only full pages extend `base.html`. Existing tests cover cells; Task 1 asserts the Ask partial has no `pl-sidebar`.
3. A user with several roles switching role from the sidebar must land on that role's home with the right nav (existing `switch_role` POST stays a `<form method="post">`). Test in Task 1.
4. Phone width: the sidebar is an off-canvas drawer below 992px and the page never scrolls sideways; wide tables scroll inside their panel. Checked by screenshots in every page task.
5. Dark mode: no text with only a light-theme colour (e.g. white text on light-blue heat cells). Checked by dark screenshots in every task.

---

### Task 1: Tokens and app frame (inline, before anything else)

**Files:**
- Modify: `static/css/polaris.css` (rewrite tokens + Bootstrap variable overrides; add frame + components; keep existing component classes used by templates: `.pl-badge*`, `.pl-cell*`, `.heatmap…`, `.grade-sheet…`, etc., restyled not renamed; remove `.pl-ask-launch`, `.pl-has-launcher`)
- Modify: `templates/base.html` (fonts + icons links; frame markup)
- Create: `templates/includes/sidebar.html` (replaces `includes/navbar.html`, which is deleted)
- Modify: `templates/includes/offering_header.html` (page head band with chips + underline tabs)
- Create: `apps/assistant/templates/assistant/launcher.html`; Modify: `apps/assistant/templates/assistant/panel.html` (chat styling, launcher removed)
- Modify: `apps/core/navigation.py` (icon per nav item)
- Create: `e2e/test_screens.py` (screenshot harness, marker `screens`); Modify: `pyproject.toml` (marker + `addopts = "-ra --strict-markers -m 'not e2e and not screens'"`), `.gitignore` (`screens/`)
- Test: `apps/core/tests/test_frame.py`

**Interfaces:**
- Produces (CSS classes every page task uses): `.pl-pagehead` (full-bleed white band, first child of `main`), `.pl-pagehead__row` (flex: title left, actions right), `.pl-pagehead__title` (h1), `.pl-chip` with `--ok`, `--warn`, `--muted`, `--ai` modifiers, `.pl-tabs` (underline tabs inside the page head), `.pl-panel` / `.pl-panel__head` / `.pl-panel__body`, `.pl-kpis` + `.pl-kpi` (`.pl-kpi__label`, `.pl-kpi__value`, `.pl-kpi__note`, modifier `--alert`), `.pl-po` (PO number tag), `.pl-pill` with `--ok`, `--below`, `--none` (score pill: dot + number), `.pl-track` + `.pl-track__fill` (thin progress bar), `.pl-btn-ai` (gradient AI button), `.pl-ai-card` (gradient-bordered card).
- Produces (template blocks in `base.html`): `{% block breadcrumbs %}` (now rendered in the app bar), `{% block content %}` (inside `<main id="main" class="pl-content">`), `{% block head %}` (pages add `<link rel="stylesheet" href="{% static 'css/pages/<page>.css' %}">` here), `{% block chart_js %}`, `{% block scripts %}`. A page head is markup in `content`, not a block.
- Produces: `nav_items_for(role, path) -> list[dict]` items now also carry `"icon": str` (a Bootstrap Icons name without the `bi-` prefix).
- Produces: `e2e/test_screens.py` — `uv run pytest -m screens -k <page>` writes `screens/<page>-<light|dark>-<1440|390>.png` from a `seed_demo --small` database; pages registered in `PAGES = {"department": ("head", "/department/"), "student-profile": ("student", "/me/"), "course-overview": ("instructor", <first open offering of the instructor>), "grade-sheet": (...), "syllabus-review": (...), "teaching": ..., "login": (None, "/login/")}`. Page tasks add their own entry if missing.

- [ ] **Step 1: Write the failing tests** in `apps/core/tests/test_frame.py`:
  - `test_sidebar_marks_active_item_with_icon`: head on `/department/` → html contains `class="pl-sidebar`, the department link carries `aria-current="page"`, and `bi-` appears in that link.
  - `test_ask_button_is_in_the_app_bar`: instructor page → the `pl-appbar` header contains "Ask POlaris"; `pl-ask-launch` not in html.
  - `test_ask_partial_has_no_frame`: POST to `assistant:ask` (fake client as in `apps/assistant/tests/test_views.py`) → response has no `pl-sidebar`.
  - `test_login_page_has_no_sidebar`: anonymous GET `/login/` → no `pl-sidebar`, 200.
  - `test_role_switch_form_in_sidebar`: user with head+instructor → sidebar contains a `<form method="post" action="/…switch-role…">` and "View as".
  - `test_fonts_and_icons_are_pinned`: html contains `family=Geist:wght@400;500;600;700` and `bootstrap-icons@1.11.3`.
  - `test_nav_items_have_icons`: `nav_items_for("head", "/department/")` → every item has a non-empty `"icon"`.
- [ ] **Step 2: Run** `uv run pytest apps/core/tests/test_frame.py -q` → FAIL.
- [ ] **Step 3: Implement** the frame: sidebar (brand with amber star glyph `✦`→ use an inline SVG star, "View as" switcher form, nav with icons, user + theme toggle at the bottom; `offcanvas-lg offcanvas-start` so it is a drawer below 992px), app bar (menu button `d-lg-none`, breadcrumbs, `{% include "assistant/launcher.html" %}` when `assistant_enabled`), tokens and components in `polaris.css`, offering page head, chat-styled Ask panel. Delete `includes/navbar.html` once nothing includes it.
- [ ] **Step 4: Run** `uv run pytest -q -p no:cacheprovider` → all pass (including the new 7); `uv run ruff check . && uv run ruff format --check .`; `uv run pytest -m e2e -q` → 3 passed.
- [ ] **Step 5: Screens**: `uv run pytest -m screens -k "teaching or login or course-overview"` and look at every PNG (light/dark × desktop/phone). Fix anything broken. One pass.
- [ ] **Step 6: Commit** `git commit -m "Redesign: tokens, app frame, course page head and Ask POlaris in the app bar"`; PR into develop; merge on green. Page tasks branch from this merge.

### Task 2: Department overview + KPIs

**Files:** Modify `apps/reports/selectors.py` (add `DepartmentKPIs`, `department_kpis`, include `"kpis"` in `department_context`), `apps/reports/templates/reports/department.html`; Create `static/css/pages/department.css`, `apps/reports/tests/test_department_kpis.py`.

**Interfaces:**
- Consumes: Task 1 classes; `POSummary(po, mean, n_evidence, n_attaining)`, `CoverageMatrix.flagged -> list[CoverageTotal(po, value, course_count, flags)]`, `CompletionRow.fully_published`.
- Produces: `department_kpis(summaries: list[POSummary], coverage: CoverageMatrix, completion: list[CompletionRow], threshold: Decimal) -> DepartmentKPIs`, frozen dataclass with `avg_score: Decimal | None` (mean of non-None `mean`s, quantized 0.1 half-up), `n_pos_scored: int`, `attaining: int` (Σ n_attaining), `with_evidence: int` (Σ n_evidence), `rate: Decimal | None` (attaining/with_evidence ×100, 0.1), `attention: tuple[ProgramOutcome, ...]` (POs flagged in coverage ∪ POs with mean < threshold, ordered by number, no duplicates), `published: int`, `courses: int` (len(completion)).

- [ ] **Step 1: Failing tests** in `test_department_kpis.py` (pure, build `POSummary`/`CoverageTotal` objects with `SimpleNamespace` or factories):
  - `test_average_ignores_pos_without_evidence`: means 71.6, 71.3, None → `avg_score == Decimal("71.5")`, `n_pos_scored == 2`.
  - `test_rate_is_attaining_over_evidence`: (104 of 120) + (71 of 80) → `rate == Decimal("87.5")`, `attaining == 175`, `with_evidence == 200`.
  - `test_attention_is_flagged_or_below_threshold_once`: PO 8 flagged, PO 3 mean 55 < 60, PO 9 flagged and below → `[po.number for po in attention] == [3, 8, 9]`.
  - `test_no_data_gives_none_not_crash`: empty lists → `avg_score is None`, `rate is None`, `courses == 0`.
  - `test_department_page_shows_kpis` (view test via existing department test fixtures): page contains "Average PO score", "Meeting the threshold", "POs needing attention".
- [ ] **Step 2: Run** `uv run pytest apps/reports/tests/test_department_kpis.py -q` → FAIL.
- [ ] **Step 3: Implement** `department_kpis` and the page per the mockup: page head (title "Department overview", chip with the filter's term span, Export PDF / Export Excel buttons kept as the same forms/buttons, filters row under it), KPI strip, "PO performance" panel + "Needs attention" panel (flag list from `kpis.attention` + `.pl-ai-card` that opens Ask POlaris via `data-bs-toggle="offcanvas" data-bs-target="#pl-ask"`, only when `assistant_enabled`), heat map panel, attainment panel, completion panel. Keep every link, filter field name and export form.
- [ ] **Step 4: Run** full suite + `test_department*.py` query budgets unchanged + e2e head path; `uv run pytest -m screens -k department`, review the 4 PNGs, one fix pass.
- [ ] **Step 5: Commit** `"Redesign: department overview with summary numbers"`; PR; merge on green.

### Task 3: Student profile

**Files:** Modify `apps/reports/templates/reports/student_profile.html` (and `po_detail.html`, `student_course.html` page heads only); Create `static/css/pages/student.css`.
**Interfaces:** Consumes Task 1 classes. Produces nothing shared.
- [ ] **Step 1: Failing test** in `apps/reports/tests/test_student_profile.py`: `test_profile_has_page_head_and_po_rows` → profile html contains `pl-pagehead`, the student's full name, and for each PO a `<tr>` whose first cells read "<number>" and "<short name>" (keep the table semantics the e2e test relies on).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement**: page head (name, cohort, curriculum, threshold chip), the summary sentence as lead text, chart panel restyled (action-blue bars, star-amber threshold line, chart colours read from CSS variables so dark mode works), PO rows with `.pl-pill` + `.pl-track` evidence bar + "n courses". One column at 390px.
- [ ] **Step 4: Run** full suite + e2e student path; `-m screens -k student-profile`; one fix pass.
- [ ] **Step 5: Commit** `"Redesign: student profile"`; PR; merge on green.

### Task 4: Course overview + setup checklist

**Files:** Modify `apps/catalog/templates/catalog/offering_home.html`, `templates/includes/setup_checklist.html` (shared by overview, setup and results pages); Create `static/css/pages/course.css`.
**Interfaces:** Consumes Task 1 classes; `status` (SetupStatus: `has_los`, `has_assessments`, `has_assessment_lo`, `has_lo_po`, `has_students`, `done_count`, `is_complete`), `perms_for`, `student_count`.
- [ ] **Step 1: Failing test** in `apps/catalog/tests/` (new `test_offering_home_design.py`): checklist renders an `<ol>` with 5 steps in order (Learning outcomes, Assessments, Assessment → LO weights, LO → PO weights, Students enrolled), each with a done/to-do word for screen readers; "Setup checklist" heading still present; the "Set up from the syllabus" card appears only when `perms_for.can_edit` (two assertions: editable offering yes, closed term no).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** the stepper checklist (numbered, since it is a sequence; done steps show ✓ and a short count where cheap — no new queries), the gradient-bordered "✦ Set up from the syllabus" card linking to `ingestion:start`, and a "Course facts" panel (students, term status chip, instructors).
- [ ] **Step 4: Run** full suite (`test_setup_views.py` included) + e2e instructor path; `-m screens -k course-overview`; one fix pass.
- [ ] **Step 5: Commit** `"Redesign: course overview and setup stepper"`; PR; merge on green.

### Task 5: Grade sheet

**Files:** Modify `apps/grading/templates/grading/sheet.html`; Create `static/css/pages/grades.css` (move `.grade-sheet…` rules there from `polaris.css` if Task 1 left them).
**Interfaces:** Consumes Task 1 classes. Must keep: every cell `id`, input `id`/`name`/`aria-label`/`hx-*`, the publish buttons' accessible names ("Publish <name>"), the modal ids, `data-history-url`.
- [ ] **Step 1: Failing test** in `apps/grading/tests/test_sheet_views.py`: `test_sheet_has_toolbar_and_status_chips` → html contains a toolbar with the student count and an "Upload Excel" link (existing upload URL), and each column header contains a chip reading "Published" or "Draft".
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement**: spreadsheet surface in a `.pl-panel`, sticky header row + sticky first column, compact cells with clear focus ring, draft amber dot, column header chips, toolbar with legend.
- [ ] **Step 4: Run** sheet tests (query budget unchanged) + full suite + e2e instructor path; `-m screens -k grade-sheet`; one fix pass.
- [ ] **Step 5: Commit** `"Redesign: grade sheet"`; PR; merge on green.

### Task 6: Syllabus review

**Files:** Modify `apps/ingestion/templates/ingestion/review.html` (+ `start.html`, `job.html` styling to match); Create `static/css/pages/ingestion.css`.
**Interfaces:** Consumes Task 1 classes; draft origins already in the form (`origin`: document / derived / ai_suggested / manual).
- [ ] **Step 1: Failing test** in `apps/ingestion/tests/test_review_view.py` (or the existing review test file): a READY job's review page shows chip text "✦ AI-suggested" for an AI weight, "From the document" for a learning outcome, and the sticky action bar with "Discard", "Save draft", "Apply to course".
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** per spec "Syllabus review" + "Builder check" item 4: chips (From the document / Derived / ✦ AI-suggested / Edited), source quote shown on hover and focus (`title` + visually-hidden text), warnings panel first, sections as panels, sticky action bar. Template-only.
- [ ] **Step 4: Run** ingestion tests + full suite; `-m screens -k syllabus-review`; one fix pass.
- [ ] **Step 5: Commit** `"Redesign: syllabus review"`; PR; merge on green.

### Task 7: Sweep and release

- [ ] **Step 1:** After Tasks 2–6 are merged, add every remaining full page to `PAGES` (setup, mapping, results, history, terms, courses, offerings, outcomes, enrollments, upload, export status, attainment students, po detail, student course) and run `-m screens`. Fix overlaps, unreadable dark-mode text, pages without a heading, horizontal page scroll. Commit `"Redesign: sweep of the remaining pages"`.
- [ ] **Step 2:** Full suite + e2e + lint green; release PR `release/v0.11.0` into `main` (e2e runs there); merge; tag `v0.11.0`. CD (`cd.yml`) deploys it; confirm the run is green and the live site serves the new CSS (`curl` the department page via `railway ssh` test client as in earlier checks).
