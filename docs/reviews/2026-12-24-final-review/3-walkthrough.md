# POlaris v0.11.0: final visual and functional walkthrough (24 Dec 2026)

Repo: `~/dev/polaris` (main, e21c4d1, working tree clean; nothing in the repo was edited). Every run used the isolated DB `polaris_finalqa` (pytest created `test_polaris_finalqa`), with `OPENAI_API_KEY=test-invalid`.

## How this was checked (method)

- **Golden paths**: `uv run pytest -m e2e -q`. These are the repo's three Playwright tests (instructor, student, head) against a live server.
- **Screenshots**: `uv run pytest -m screens -q`. This is the repo harness. It covers 32 pages, each in light and dark at 1440 and 390 px wide, which makes 128 PNGs in `~/dev/polaris/screens/` (`<page>-<theme>-<width>.png`).
- **Extra harness**: `scratchpad/final-review/harness/test_extra_screens.py`. It reuses the repo helpers and covers pages missing from `PAGES`:
  - head views of a student and of a student's PO
  - course, offering and PO edit pages, and PO delete
  - syllabus job in "reading" and "failed" states
  - Ask POlaris panel open, and the phone sidebar drawer open
  - keyboard focus on the sidebar and on a grade cell
  - 404 (signed out and signed in), 403 (closed term), and an expired reset link
  - the CDN-blocked case: requests to fonts.googleapis.com, fonts.gstatic.com and cdn.jsdelivr.net aborted in Playwright

  Output is in `scratchpad/final-review/screens-extra/`.
- **Sweep of all 32 PAGES at 390 and 1440 px**, checking:
  - `scrollWidth > clientWidth`, i.e. horizontal scroll of the whole page
  - console and page errors
  - body text matching `None`, `NaN`, `undefined`, `{{`, `{%`, `TODO`, `lorem`, `0 of 0`, `null`

  Results are in `screens-extra/overflow-all.txt`.
- **Code checks**: a template scan for icon-only buttons and links without an accessible name; CSS variables that are used but never defined; `:focus-visible` rules; 404/500 templates; dead templates.
- Then I looked at every screenshot. Phone shots were cut into readable pieces locally (not committed).

Screenshots are not committed. `screens/` paths come from `uv run pytest -m screens` (gitignored); `SP/` paths were extra shots from a one-off copy of the harness on the reviewer's machine. Regenerate with the screens harness if needed.

## Test results

| Run | Result |
|---|---|
| `pytest -m e2e` (3 golden paths) | **3 passed** (12.8 s) |
| `pytest -m screens` (32 pages × 4) | **32 passed** (7 min 38 s) |
| Extra harness | 23 passed after two selector/expectation fixes in my own script. Not app bugs: a student opening `/department/` gets 404 **by design** (`require_role` hides pages), and the grade input class is `.grade-input` |
| Phone overflow sweep | **0 of 32 pages** scroll sideways at 390 px. Wide tables scroll inside their panels instead |
| Console errors | **none** on any page |
| Bad text (None/NaN/`{{`/0 of 0…) | **none** on any page |
| Icon-only controls without a name | **none**. All have `aria-label` or are `.btn-close` |
| Undefined CSS variables | **none** |

## Defects

### Demo-breaking

None found. Every demo page loads, has no console errors, and the three golden paths pass.

### Visible

1. **The 404 and 500 pages are Django's bare defaults.**
   - Where: any wrong URL, a stale link, or a page the current role may not open (wrong role returns 404 by design). Both themes, both widths.
   - What's wrong: the page shows "Not Found" in Times New Roman on white, with no frame, no logo and no way back. A server error would show the same kind of bare "Server Error (500)". There is no `404.html` or `500.html` anywhere (only `templates/403.html`). This is the one screen that looks completely un-redesigned.
   - Screenshots: `SP/screens-extra/404-anon-light-1440.png`, `SP/screens-extra/404-signed-in-light-1440.png`, `…-dark-390.png`
   - Fix: add `templates/404.html` (extend `base.html`, like `403.html`) and a **standalone** `templates/500.html` (no context processors or DB, inline or static CSS only).

2. **The PO set page lists outcomes in scrambled order** (5, 4, 10, 6, 2, 7, 1, 8, 11, 9, 3).
   - Where: head → Outcomes → "2023 curriculum". Every theme and width.
   - Why: `po_set.outcomes.annotate(links=Count("lo_weights"))` adds a GROUP BY, and since Django 3.1 `Meta.ordering` is ignored in GROUP BY queries (Django 6.1.2 here).
   - Screenshots: `~/dev/polaris/screens/po-set-light-1440.png`, `po-set-dark-1440.png`
   - Fix: add `.order_by("number")` at `apps/catalog/views.py:338` and `:365` (the 400 re-render path). The other `annotate()` queries in the codebase already have an explicit `order_by`.

3. **Syllabus reader trap on a course that already has grades.**
   - Where: CSE 311 (it has published grades). Course overview → "Upload syllabus" → read → review page.
   - What's wrong:
     - The overview's violet "Set up from the syllabus" card is still offered.
     - On the review page, the red "This course already has grades, so applying a syllabus is not possible" sits next to a fully enabled blue **Apply to course** button.
     - A live demo of the AI reader on a graded course ends in a refusal.
   - Screenshots: `screens/course-overview-light-1440.png`, `screens/syllabus-review-light-1440.png`, `screens/syllabus-start-light-1440.png`
   - Fix: in `apps/ingestion/templates/ingestion/review.html:25`, disable the Apply button (and add a short reason) when `has_grades`. Optionally hide or soften the card in `apps/catalog/templates/catalog/offering_home.html:13-19` when the offering has grades.
   - **For the demo**: show the AI reader on an offering with no grades yet.

4. **On the phone, the PO detail page breaks the "PO 1" chip onto two lines** ("PO" over "1"), next to the title.
   - Where: student → PO detail, 390 px. This is the student page the spec says must work on a phone.
   - Screenshot: `screens/po-detail-light-390.png` (top of the panel)
   - Fix: `white-space: nowrap; flex: none` on the PO chip in `static/css/pages/student.css`.

### Polish

Grouped by theme. Each item gives the page, viewport/theme, screenshot and likely file.

**Consistency**
- **Setup checklist wording differs between pages and rows.**
  - Overview shows "Done / 3 added / Done / Done / 11 enrolled". Setup shows "Students enrolled: Done".
  - The spec mock had "4 added" for learning outcomes.
  - Screenshots: `screens/course-overview-light-1440.png`, `screens/setup-light-1440.png`
  - File: `templates/includes/setup_checklist.html`
- **Scores show differently on the history pages.**
  - History shows raw DB values: "score: — → 88.00", "is excused: — → no". The sheet shows "88".
  - The department history also uses the term code "2026F", while everywhere else says "Fall 2026".
  - Screenshots: `screens/history-light-1440.png`, `screens/department-history-light-1440.png`
  - Files: the audit diff rendering in `apps/reports` (history template/formatter)
- **Threshold formatting**: "Threshold 60.0" on the dashboard and profile, "Threshold 60" on the attainment page.
  - Screenshot: `screens/attainment-students-light-1440.png`
- **Dashes**: the attainment table mixes "–" (en dash) for no data with "—" (em dash) elsewhere.
  - Screenshot: `screens/department-light-1440.png`
  - File: `reports/department.html`
- **Export buttons are in different places**: in the top bar on the department page, inside the content on Results.
  - Screenshot: `screens/results-light-1440.png`
- **Export status uses a green button**: "Download PDF" is `btn-success`. Every other primary action is action-blue.
  - Screenshot: `screens/export-status-light-1440.png`
- **The amber rule is broken in a few places.** The spec reserves amber for the logo star and the draft dot only. Amber is also used for:
  - the "Threshold" chip flag and the threshold line on the student chart
  - the "In progress" chips
  - the 403 lock icon

  Screenshots: `screens/student-profile-light-1440.png`, `screens/student-course-light-1440.png`, `SP/screens-extra/403-closed-term-light-1440.png`. Files: `static/css/pages/student.css`, `templates/403.html`.
- **Generic dropdown placeholder**: "- Select an option -" on enrollment import and new offering.
  - Screenshots: `screens/enrollment-import-light-1440.png`, `screens/offerings-light-1440.png`
  - File: the form `empty_label` in `apps/catalog/forms.py`
- **Offering edit** has "Back to offerings" under Save. Other forms put "Cancel" next to Save.
  - Screenshot: `SP/screens-extra/offering-edit-light-1440.png`
- **Course edit** shows "3,0" and "5,0" (localized decimals). The catalog list shows "3" and "5".
  - Screenshot: `SP/screens-extra/course-edit-light-1440.png`

**Navigation and frame**
- **Sidebar highlights the wrong item**: "Overview" is highlighted on Department history and on Enrollment import. The breadcrumb for the import says Offerings.
  - Screenshots: `screens/department-history-light-1440.png`, `screens/enrollment-import-light-1440.png`
  - File: the `section` / active logic in `apps/core/navigation`
- **Empty top-bar breadcrumb** on My courses (`teaching`), Export status and the 403 page.
  - Screenshots: `screens/teaching-light-1440.png`, `screens/export-status-light-1440.png`
- **On the phone, course tabs hide "Results/History" off the right edge** with no fade or scroll hint. When Results is the active tab, its underline is half off-screen.
  - Screenshot: `screens/results-light-390.png`
  - File: `.pl-tabs` in `static/css/polaris.css`
- **On the phone, tables scroll sideways inside panels with no hint.** The key column is often the hidden one:
  - department "Meeting threshold" bars
  - My courses Status/Setup
  - grade upload map "Means"
  - class list e-mails

  Screenshots: `screens/department-light-390.png`, `screens/teaching-light-390.png`, `screens/grade-upload-map-light-390.png`, `screens/enrollments-light-390.png`. Head and instructor pages only; the student pages are fine.

**Details**
- **Grade upload "Match the columns"**: the table's square corners poke over the rounded panel top. `.table-responsive` sits inside `.pl-panel` without `overflow:hidden`.
  - Screenshot: `screens/grade-upload-map-light-1440.png`
  - Files: `apps/grading/templates/grading/upload_map.html:18`, `static/css/pages/course.css`
- **Grade upload "Match the columns": a "Final" column isn't auto-matched to "Final exam".** The difflib ratio is 0.67, below the 0.75 cutoff, so it defaults to "— ignore this column —".
  - This only matters if the demo gradebook uses the header "Final".
  - File: `apps/grading/upload.py:161`
- **Phone map table**: student numbers wrap mid-number ("2024-/0001").
  - Screenshot: `screens/grade-upload-map-light-390.png`
- **Upload help text**: `<code>` samples use Bootstrap's default pink (`85,5`, `muaf`), which is outside the palette.
  - Screenshot: `screens/grade-upload-light-1440.png`
  - Fix: a `code` colour token in `polaris.css`
- **Syllabus review**:
  - The assessment "remove" checkboxes have no column header or label text; the LO rows say "Remove".
  - The LO→PO "Total" row shows a red "0" under every unmapped PO, so it reads like nine errors. The same is true of "PO coverage" on Mapping.
  - Screenshots: `screens/syllabus-review-light-1440.png`, `screens/mapping-light-1440.png`
- **Student course page**: assessment name and kind repeat ("Midterm / Midterm", "Homework / Homework").
  - Screenshot: `screens/student-course-light-1440.png`
- **PO detail (desktop)**: the LO text is cut at a fixed number of characters ("…conditionals, loops and func…") even with plenty of room.
  - Screenshot: `screens/po-detail-light-1440.png`
- **Courses / New course panel**: no gap between the panel title and the first label. Offerings "Instructors" uses a heading size, not the label style.
  - Screenshots: `screens/courses-light-1440.png`, `screens/offerings-light-1440.png`
- **Enrollment import** says "Nothing is saved until you confirm." twice (subtitle and next to the button).
- **Ask POlaris panel**: the header subtitle repeats the intro paragraph ("never students or grades").
  - Screenshot: `SP/screens-extra/ask-panel-light-1440.png`
- **Edit term** title uses the code ("Edit term 2026F"), not the name.
  - Screenshot: `screens/term-edit-light-390.png`
- **Dead file**: `templates/includes/navbar.html` (old design: "◐ Theme", `pl-navbar`). Nothing includes it; only a test mentions "navbar".

**If jsDelivr / Google Fonts are blocked** (e.g. a strict campus network). The layout holds and Geist falls back to the system font cleanly. But Bootstrap Icons vanish, which causes:
- **Phone menu button is blank.** It's a 40 px empty square, and it's the only way into the sidebar on phone. `SP/screens-extra/nocdn-department-light-390.png`, `SP/screens-extra/nocdn-student-profile-light-390.png`
- **Theme toggle is blank** on desktop and phone.
- **Export buttons show a tofu box** before the text. `SP/screens-extra/nocdn-department-light-1440.png`
- **Warning triangles and other status icons disappear.** The wording still carries the meaning, so the rule "colour is never the only signal" still holds.

All of these controls have `aria-label`, so screen readers are fine. The fix is visual only: give `.pl-iconbtn` a text fallback (e.g. "Menu"), or vendor the icon font into `static/vendor/`.

## Demo-data notes (not defects)

- In the small seed, the demo student chosen by the harness (Furkan Özkan) is **below threshold on every PO** (all red ↓). If production uses the same seed, open a student with a mix of ✓ and ↓, e.g. the "slide example" Elif Yıldız, so the profile shows both states.
- `apps/ingestion/tests/conftest.py` puts "Course weights sum to 100%." in the warnings fixture. That's why a success sentence shows as a yellow warning in the review screenshot. It's test data only.
- Password reset sends to the console only on production, so don't demo "Forgot your password?" end to end.

## Looks good (what was checked and passed)

- **Login, password reset, expired reset link**: brand mark, tagline, white panel, focus ring on email, dark mode, phone.
- **Department dashboard** (light/dark, 1440/390):
  - KPI strip numbers agree with the tables (67.1 average, 162/227 = 71.4 %, 4 POs flagged, 0/5 published).
  - Heat-map totals and the ⚠ footnotes agree.
  - The attainment cells agree with the drill-down. For example, PO 1 cohort 2023 shows 5/10 on the dashboard, and the attainment page lists 5 below and 5 attains.
- **Course overview**: numbered checklist with connector line, AI card styling, course facts; dark mode.
- **Grade sheet**: sticky header and student column, Published/Draft chips, legend, focus ring plus row highlight on the active cell (`SP/screens-extra/focus-grade-cell-light-1440.png`); dark mode; the phone table scrolls inside its panel.
- **Grade upload**: steps 1–4, the check page summary, drafts table.
- **Syllabus review**: sticky review bar, origin chips (document / derived / AI / edited), the AI-reason panel, dark mode, phone stacking. Syllabus start, plus "reading" and "failed" job states.
- **Student profile, PO drawer, PO detail, student course**:
  - Score pills always pair an icon with the number.
  - "No evidence" shows a grey dash.
  - The chart has a threshold line.
  - Layout stacks properly on phone.
  - Head view of a student and of a student's PO.
- **Setup, mapping, results, history, LO and assessment forms, terms, courses, offerings, enrollments, enrollment import, outcomes, term/course/offering/PO edit, PO delete (blocked message), export status**: all in the new frame, light and dark.
- **Ask POlaris panel** (light/dark, desktop/phone): avatar, suggestion chips, input pinned at the bottom.
- **Phone sidebar drawer** (light/dark): role switcher, nav, user, theme toggle.
- **403 page** (closed term): framed, clear message, "Go back".
- **Keyboard**: a "Skip to content" link exists; `:focus-visible` gives a 2 px action-blue outline, visible on sidebar links in light and dark (`SP/screens-extra/focus-tab-dept-*.png`); form controls get a 3 px focus ring.
- **No placeholder or debug text, raw template syntax, None/NaN or typos** in the UI copy. The "of of" in PO 8 is the official wording, kept on purpose per the seed migration's comment.
