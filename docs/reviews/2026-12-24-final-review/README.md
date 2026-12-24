# Final review before the 29–30 Dec demo (24 Dec 2026)

A whole-project review of POlaris v0.11.0 (`main` at `29aa3c4`, the version live on Railway), done two days before the final demo and printed reports. Read this page first. The four detailed reports are next to it.

## How it was checked

Four separate read-only reviews ran in parallel. None of them changed the code, GitHub, Railway or production data.

| Report | What it did |
|---|---|
| [1-grading-audit.md](1-grading-audit.md) | Read the course brief, guidelines, report format and syllabus PDFs. Listed every graded requirement with its page, then checked each one against the repo, PRs, Actions runs and the board. Marked DONE only where it saw the evidence. |
| [2-code-audit.md](2-code-audit.md) | Read the score math, permissions, settings, AI features and file imports. Each suspected bug was reproduced with a throwaway test against the real views and services before it was reported. |
| [3-walkthrough.md](3-walkthrough.md) | Ran the unit, browser (Playwright) and screenshot suites. Took 32+ pages at desktop (1440 px) and phone (390 px), light and dark, and with the font/icon CDNs blocked. Every screenshot was then checked by eye. |
| [4-repo-cicd-prod.md](4-repo-cicd-prod.md) | Checked the repo, branches, tags, workflows and run history, the project board and contributor stats. Probed production without logging in: health, headers, 404s, admin. |

## Bottom line

The app is in good shape. The code audit found 0 Critical issues. All unit tests (1,835), the 3 browser golden paths and the 32-page screenshot suite pass. No page shows a wrong PO score, and nothing blocks the demo. No API key or production secret has ever been committed.

The biggest risk is the paperwork, not the app.

## 1. Points at risk, highest first

1. **Neither final report exists yet** (CSE 311 and CSE 321). That's roughly 8–10 hours each with figures.
2. **The CSE 321 report owner needs confirming.** Board item S9-02 is assigned to a member with little recent git activity, and both reports print each member's contribution chart. The team should agree who writes it.
3. **No recorded PR reviews.** 61 PRs were merged, and each was merged by its author. #39 and #40 went from a feature branch straight to `main`. Sections 2 and 4 of the CSE 311 report should describe this as it happened.
4. **The project board was rebuilt on 23 Dec from the PR history,** so every item carries that date. It is also private, so the instructor can't see it yet. The report should say so honestly. `docs/process/velocity.md` stops at Sprint 8: add Sprints 8–10 (31, 30, 3 points).
5. **The Getting Real table in the spec lists practices that didn't happen:** staging in Sprint 2, weekly tags, an async stand-up thread, the AI accuracy test. Keep only the rows backed by a PR or screenshot.
6. **CSE 321 figures are out of date.** The architecture figure shows "planned" boxes and Claude (we use OpenAI). The spec describes nightly backups that were never built.
7. **No GitHub Releases and no LICENSE.** There are 5 version tags with no release notes.

## 2. App fixes (small, one PR, then v0.11.1)

- **Error pages:** 404 and 500 use Django's plain default pages. Only 403 has a designed page.
- **PO order:** the PO set page lists outcomes out of order. In `apps/catalog/views.py`, the queries at lines 338 and 365 need `.order_by("number")`.
- **Apply on a graded course:** "Apply to course" stays clickable on a course that already has grades (`ingestion/review.html:25`).
- **Drill-down vs filters:** the heat-map drill-down ignores the dashboard's cohort and term filters (`apps/reports/views.py:94-103`).
- **Opening a term:** opening a planned term doesn't refresh the stored scores, so its summary says "no evidence" until `rebuild_scores` runs.
- **Minor:**
  - The "PO 1" chip breaks onto two lines on the student PO page at phone width.
  - A score of 59.95–59.99 shows as "60.0" but is still marked below threshold.
  - About 30 polish items are listed in report 3.

## 3. Repo clean-up

- **README:** add the live URL, a feature list, and the CI/CD and branching model.
- **Spec:** the top section still says Claude and "v0.9.0".
- **Board:**
  - 19 items have no owner, and 10 Done items have no PR link.
  - The instructor needs access to the board (invite or make public).
- **Branches and issues:**
  - Delete the 12 merged remote branches.
  - Close or resolve issue #12.
- **Commit authors:** add a `.mailmap` so each person's commits count under one name.
- **Deploy check:** the CD check only confirms `/healthz` returns 200. It doesn't confirm the new version is the one answering.

## 4. Demo prep

- **OpenAI credit:** the AI features use a shared $10 credit. Check the balance on 28 Dec.
- **Reseeding:** after reseeding demo data, run `rebuild_scores`, or the dashboard shows no scores.
- **AI reader:** demo it on a course with no grades. CSE 311 already has grades, so Apply is blocked there.
- **Student profile:** demo a student with mixed results (for example Elif Yıldız). The default profiled student is below threshold on every PO.
- **Password reset:** don't demo "Forgot your password?" end to end. Production email goes to the server log only.
- **Backup and rehearsal:** record a backup video, update the demo script, and rehearse on 28 Dec. Whoever demos in each course should be able to explain the AI reader, CI/CD and the score math.

## Numbers the reports can cite

- **CI:** 81 runs; 63 passed, 14 failed, 4 cancelled.
- **E2E:** 2 of 3 passed. The `release/v0.10.1` failure was fixed afterwards.
- **CD:** 2 of 2 succeeded.
- **PRs:** 61 merged, 54 into `develop` and 7 into `main`. 5 were release PRs.
- **Tags:** 5 version tags, v0.9.0 to v0.11.0.
- **Production:** `/healthz` answers in about 0.4 s when warm and about 2.5 s on a cold start.
