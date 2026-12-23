# POlaris redesign: design

*24 Dec 2026. Project size. Approach B picked by Onur ("go b"). Demo: Tue 29 – Wed 30 Dec.*

## Intent

POlaris works, but it looks like default Bootstrap: white page, plain tables, thin borders, a bare navbar. The data
underneath (PO scores, coverage heat map, attainment, AI syllabus reader, Ask POlaris) is stronger than its
presentation. Onur wants it to feel like the inside of a paid product, "in the middle of" two apps he likes:
**Storyblok's editor** and **Instantly's app** (the product you use after you subscribe, not their marketing sites).
The goal is a demo that looks finished and confident to the professor, and higher marks for innovation and polish.

What we took from each (from their real app screens, 24 Dec):

| Storyblok editor | Instantly app |
|---|---|
| Fixed app frame: narrow left navigation, a top bar per page with breadcrumb, title, a status chip ("Draft"), and actions on the right (History · Save · Publish) | Very light grey canvas, white rounded panels, lots of breathing room |
| A right-hand inspector panel with tabs and labelled fields; violet for AI and selection | One confident blue for actions, black pill buttons, an AI chat panel with an avatar and bubbles; step tabs (Setup › Configure › Test) |

## Goals

1. **A real app frame on every page**: left sidebar (role switcher at the top, navigation, user and theme at the
   bottom) and a page top bar (breadcrumb, title, status chip, actions, and the Ask POlaris button).
2. **A new visual system** (colour, type, radius, spacing) applied through Bootstrap's CSS variables, so all 64
   templates change at once without rewriting them.
3. **Five demo pages rebuilt** with real hierarchy: department dashboard, student profile, course overview, grade
   sheet, syllabus review.
4. **Ask POlaris moves into the top bar** and opens as a right-hand panel styled like a chat (avatar, bubbles). This
   also ends the floating-button-over-Save problem for good.
5. Light and dark mode both designed, not inverted.

## Non-goals

- Changing what any page does, its URLs, permissions or calculations.
- The PDF/Excel exports (`reports/pdf/*`): they keep their own print styling.
- A JavaScript framework, Tailwind, or a build step. Bootstrap 5.3 stays underneath.
- New features. (A KPI strip on the department page only shows numbers the page already computes.)

## Anti-goals (a failure even if it "works")

- **Breaking the demo paths.** The three browser tests (instructor, student, head) and the 1,779 unit tests must
  stay green; button texts, labels and accessible names they rely on do not change.
- **The generic SaaS-card kit**: every block in an identical rounded card with the same soft shadow and gradient
  washes. Panels are used by role, not everywhere.
- **Colour as the only signal.** Every coloured state keeps an icon or a word (spec §8.2).
- **Slower pages.** No new N+1 queries; the existing query-budget tests must pass.
- A student page that doesn't work on a phone.

## Constraints

- Django templates + Bootstrap 5.3.8 + HTMX 2.0.11, local vendor files. Re-skin by overriding Bootstrap's CSS
  variables (`--bs-body-bg`, `--bs-border-color`, `--bs-border-radius*`, `--bs-body-font-family`, …) in
  `static/css/polaris.css`; page-specific CSS in `static/css/pages/<page>.css`, loaded from that page's
  `{% block head %}`.
- Fonts and icons from pinned CDNs (no files downloaded into the repo): **Geist** from Google Fonts, **Bootstrap
  Icons 1.11.3** from jsDelivr. Production sends no Content-Security-Policy header, so both load.
- Every change lands by PR into `develop` with green CI (lint, test, deploy-check), then a release PR into `main`,
  where the browser tests (e2e) also run.
- Done before Sun 27 Dec, so Mon–Tue stay free for the reports and a demo rehearsal.

## Approaches

| Approach | Trade-off | Decision |
|---|---|---|
| A. Re-theme only (tokens, fonts, frame, restyled tables/buttons/chips) | ~1 day, low risk; every page changes but keeps its layout, so the demo pages still look like lists of tables | Not enough on its own |
| **B. Re-theme + rebuild the 5 demo pages** | ~2–3 days, low–medium risk (tests catch breakage); the pages the professor sees get real hierarchy | **Picked by Onur** |
| C. Full rewrite on a new CSS framework | 5+ days, breaks test selectors, eats the report time | Ruled out |

## The visual system (decided)

Layout concept: *a quiet frame and a quiet canvas, so the data is the loudest thing on screen; violet appears only
where the AI is.*

**Colour** (light / dark). Names are the CSS tokens.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--pl-canvas` | `#F4F6F9` | `#0E1218` | page background behind panels |
| `--pl-surface` | `#FFFFFF` | `#161B24` | sidebar, panels, tables |
| `--pl-line` | `#E2E6EC` | `#262E3B` | borders, dividers |
| `--pl-ink` | `#172033` | `#E6EAF1` | text |
| `--pl-muted` | `#5A6478` | `#97A1B3` | secondary text |
| `--pl-action` | `#2E59E8` | `#7C9DFF` | buttons, links, focus, active nav |
| `--pl-ai` | `#7A5AF5` | `#B19CFF` | anything AI: Ask POlaris, syllabus reader, AI-suggested values |
| `--pl-star` | `#F2A400` | `#F5B83A` | the logo's north star and the "draft" dot; nothing else |
| semantic | attained `#0E9C6A`, below `#D7353D`, none `#8891A1`, from document `--pl-action`, derived `#0E8A94` | lighter equivalents | scores and origins, always with an icon or word |

**Type**: Geist (400/500/600/700) for everything, with `font-variant-numeric: tabular-nums` on every number. Page
titles 1.5rem/600 with slight negative tracking; section titles 1rem/600; body 0.9375rem; meta 0.8125rem muted.
Sentence case everywhere; no all-caps labels.

**Shape**: panels 14px radius, controls 8px, chips and the Ask button fully rounded. Borders do the separating;
a shadow only on things that float (side panels, dropdowns, modals, toasts).

**The one bold place**: the AI. Ask POlaris and the syllabus reader get a soft violet-to-blue gradient edge and the ✦
mark; nothing else on screen uses a gradient. The brand mark is a small amber north star before "POlaris" (Polaris
is the north star).

## The frame (all pages)

```
┌─────────────┬──────────────────────────────────────────────────────────────────────┐
│ ✦ POlaris   │ Department › Overview                                                │
│             │ Department overview  [Fall 2025 – Spring 2026]  [Export PDF][Excel][✦ Ask] │
│ View as     ├──────────────────────────────────────────────────────────────────────┤
│ [Head    ▾] │                                                                      │
│             │   page content on the grey canvas, panels where they help            │
│ ▦ Overview  │                                                                      │
│ ◫ Offerings │                                                                      │
│ ▤ Terms     │                                                                      │
│ ▥ Courses   │                                                                      │
│ ◎ Outcomes  │                                                                      │
│ ▢ My courses│                                                                      │
│             │                                                                      │
│ ─────────── │                                                                      │
│ Deniz Kara  │                                                                      │
│ ◐ Theme  ⎋  │                                                                      │
└─────────────┴──────────────────────────────────────────────────────────────────────┘
```

- Sidebar 240px, white on the grey canvas. Items come from the existing `nav_items` (no new queries). Active item:
  action-blue text on a light blue pill. The role switcher (today in the user dropdown) moves to the top of the
  sidebar, keeping its "View as" label.
- Top bar: `{% block breadcrumbs %}`, `{% block page_title %}`, `{% block page_status %}` (chips),
  `{% block page_actions %}`, then the ✦ Ask POlaris button (instructor, head, admin only, as today). Pages that
  don't fill these blocks still render their own headings inside the content, so nothing breaks.
- Under 992px the sidebar becomes an off-canvas drawer opened from a menu button in the top bar.
- **Course pages**: `includes/offering_header.html` becomes the course top bar: "My courses › CSE 311", title
  "CSE 311 · Software Engineering", chips (term name, "Open" / "Term closed: read-only"), and underline tabs (Overview,
  Setup, Mapping, Grades, Results, History). One file, every course page.
- The floating launcher and its bottom padding are removed. Ask POlaris opens from the top bar into the existing
  right-hand offcanvas, restyled: header with the ✦ avatar, the user's question as a right-aligned bubble, answers
  as left bubbles, suggested questions as chips, input pinned to the bottom.

## The five pages

**1. Department overview** (`reports/department.html`, head)
```
[ Avg PO score 71.2 ] [ Meeting threshold 86% ] [ POs needing attention 4 ] [ Courses fully published 0/5 ]
┌ PO performance ───────────────────────────────┐ ┌ Needs attention ────────┐
│ PO 1 Math, science…   ✓71.6  ███████████░ 87% │ │ ⚠ PO 8 under-covered     │
│ …                                             │ │ ⚠ PO 11 not covered      │
└───────────────────────────────────────────────┘ │ ✦ Ask POlaris how to fix │
┌ Coverage heat map (full width) ──────────────────────────────────────────┐
┌ Attainment by cohort ───────────────┐ ┌ Fall 2026 completion ───────────┐
```
Filters move into the top bar area as compact controls. The four numbers come from data the view already has
(PO summary averages, attaining counts, coverage flags, completion rows).

**2. Student profile** (`reports/student_profile.html`, student; phone-first)
A header panel with the student's name, cohort, curriculum and threshold; the existing summary sentence as a
lead line; the PO chart restyled (action blue bars, threshold line); POs as a list of rows with score pill,
evidence bar and "n courses". Stacks to one column on a phone.

**3. Course overview** (`catalog/offering_home.html`, instructor)
```
┌ Set up this course ─────────────────────────────┐ ┌ ✦ Set up from the syllabus ─┐
│ ① Learning outcomes      ✓ 4 added               │ │ Upload the syllabus and the  │
│ ② Assessments            ✓ 4 added               │ │ AI fills steps 1–4 for you   │
│ ③ Assessment → LO weights ✓                      │ │ to review. [Upload syllabus] │
│ ④ LO → PO weights        ○ not started  [Open →] │ └──────────────────────────────┘
│ ⑤ Students enrolled      ✓ 41                    │ ┌ Course facts ───────────────┐
└──────────────────────────────────────────────────┘ │ 41 students · Open · 2 instr.│
```
The setup steps are a real sequence, so they are numbered. The syllabus card is shown only when the user can edit
the setup (same rule as today's upload link).

**4. Grade sheet** (`grading/sheet.html`, instructor)
A spreadsheet surface: sticky header row and sticky student column, compact cells with a clear focus ring, the
draft amber dot, column headers with a status chip (Published / Draft) and the Publish action, a toolbar above
(student count, "Upload Excel", legend). All existing ids, names, aria-labels and HTMX attributes stay.

**5. Syllabus review** (`ingestion/review.html`, instructor)
Storyblok's editor feel: a sticky top bar with Discard / Save draft / Apply to course; sections as panels;
every value carries its origin chip (✦ AI-suggested violet, "From the document" blue, "Derived" teal) with the
source quote on hover/focus; warnings in a "Check before applying" panel at the top.

## Decided by me (Onur can override)

- Geist and Bootstrap Icons from CDNs rather than vendored files (vendoring means downloading files into the repo).
- The role switcher moves from the user menu into the sidebar.
- The KPI strip on the department page; no new data, only numbers already computed.
- Dark mode stays and gets its own palette.
- Page-level CSS in `static/css/pages/`, so the page builders never edit the same file.

## Left to the builder

Exact spacing values, icon choice per nav item, chart colours within the palette, how the off-canvas sidebar is
toggled, how screenshots are taken for review (e.g. a throwaway Playwright script using the e2e login fixture).

## How we'll know it worked

1. Lint, the full suite (1,779) and the three browser tests green; no query-budget test loosened.
2. Screenshots of every rebuilt page in light and dark, desktop and phone width, reviewed before merge.
3. A sweep of all other pages in the new frame for anything broken (overlaps, unreadable text, missing headings).
4. Deployed as a release (v0.11.0) and checked on production before the demo.

## Builder check (24 Dec): calls I made

A fresh reviewer read this document against the code. Its questions, settled:

1. **The four department numbers** (a small pure helper over the data the view already loads; no new queries):
   *Average PO score* = mean of the per-PO averages shown in the table (POs without evidence left out).
   *Meeting threshold* = Σ attaining ÷ Σ students with evidence over all POs (the same counts as the table's bars).
   *POs needing attention* = POs with a coverage flag, plus POs whose average is below the threshold.
   *Courses fully published* = the completion panel's current-term count, labelled with that term's name.
2. **Strings the tests check stay as they are**: "View as", "Term closed: read-only", "Setup checklist", and the
   visible "Export PDF" / "Export Excel" buttons. Test assertions are not edited to fit new copy.
3. **Contrast**: every semantic colour gets a text shade that passes WCAG AA (4.5:1) on its background, used for
   score pills and labels; the brighter shade is kept for bars, dots and icons.
4. **Syllabus review chips** (template only): weights show their existing origin as a chip (From the document /
   Derived / ✦ AI-suggested / Edited); learning outcomes and assessments show "From the document" with the source
   quote. No ingestion data changes.
5. **PRs**: as since 9 Dec, every change is a PR into `develop`, with no mentions or assignments of teammates.
