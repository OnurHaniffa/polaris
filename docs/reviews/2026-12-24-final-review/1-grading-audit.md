# POlaris final grading audit (24 Dec 2026)

Final demo and printed reports are due Tue 29 – Wed 30 Dec. Code audited: `~/dev/polaris` at `e21c4d1`, which is `develop`. `main` is the release merge `29aa3c4`, tag `v0.11.0`. The working tree is checked out on `release/v0.11.0`, not `main`; the content is the same.

## How this audit was done (method)

- **Sources.** I turned every course PDF into text with `pdftotext -layout` and counted page breaks to get the page numbers quoted below. Short names: **B** = Team Project Brief, **G** = Team Project Guidelines, **RF** = Report Format, **SY** = Syllabus, **CICD** = "CI/CD with GitHub Actions" lecture.
- **Status rule.** **DONE** means I saw the evidence myself: a file, a PR, an Actions run, a GitHub API response or a live HTTP response. **PARTIAL** means some evidence exists but the item as graded is not finished. **MISSING** means I found no evidence. **Could not verify** means checking it needed access I didn't use: logging in to the live app, Railway, or teammates' machines.
- **GitHub checks.** All read-only: `gh pr list` (61 PRs), the stats/contributors and stats/code_frequency API, `gh run list` (86 runs), project #2 items and fields, the GraphQL `createdAt` of the project, releases, branches and branch protection.
- **Live app checks.** Unauthenticated GETs only. `/healthz` returned 200 in 0.49 s, `/login/` returned 200, and `/` redirected (302) to login. I did not log in, so I did not check any page behind login on production.
- **Drive.** One read-only search for final-report drafts. It found only the instructor's team sheet, "CSE 3xx Project Teams – Fall 2026", which I read.

---

## 1. Requirements checklist

### 1a. Shared requirements (both courses)

| # | Requirement (quote, source) | Status | Evidence checked |
|---|---|---|---|
| 1 | "Every team uses Python+Django." (B p22; G p9) | DONE | `pyproject.toml`: `django~=6.1` |
| 2 | "Code lives in your team's GitHub repository." (G p9) | DONE | github.com/OnurHaniffa/polaris, public, default branch `develop` |
| 3 | "Exactly 4 members, in the same team for CSE 311 and CSE 321." (G p9, p12) | Waived per your 19 Oct decision | Team sheet lists 3 members (Zeynep Uygun, Fatmanur Demir, Onur Haniffa), Nov 12 session "OK". Not treated as a risk here, as you asked |
| 4 | "Register… members, team name and GitHub repo link" (G p12–13) | DONE | Instructor's sheet, Master tab: POlaris row with the repo URL |
| 5 | "Design and develop a Web-based system to manage & maintain PO scores" (B p1; G p2) | DONE | Apps: catalog, outcomes, grading, scoring, reports. CI on the merge to main (run 51463235488) shows 1,835 tests passed and 93% coverage |
| 6 | "score = Σ (weight × score) ÷ Σ weights" (G p6, Elif example) | DONE | `apps/scoring/engine.py`, golden tests (S1-06, PR #7). The midterm report says Elif reproduces as PO1 85.0 and PO2 82.9. I did not re-run it, but CI is green |
| 7 | "Each course ties its learning outcomes to POs with a weight on 1–5" (G p7) | DONE | LOPOWeight model, weight grids (S2-05), spec D1 |
| 8 | "Our department's 11 Program Outcomes" (G p4) | DONE | S1-05 data migration, official 11 POs |
| 9 | Design questions: "Who provides the program outcomes? … What does/can the department head do?" (G p8; B p21) | DONE in spec, PARTIAL for the graders | Answered in `POLARIS-PROJECT-SPEC.md` §1.5. Neither final report has a section for them, so they will only reach the graders if the demo or the CSE 321 Introduction states them |
| 10 | "Delivering only the basic functionality means… average performance." (B p22; G p9) | DONE (beyond baseline) | Tier 1 and Tier 2 work merged: bulk upload (#21, #22), AI syllabus reader (#24–#30, #32, #46), profile v2 (#35), heat map (#36), materialized views (#37), attainment (#38), filters (#39), PDF/Excel exports (#40), audit viewer (#44), Ask POlaris chat (#45), e2e tests (#48), redesign (#54–#62) |
| 11 | "Example: generating a report on student performance; auto-configure via syllabus upload, bulk grade ingestion." (G p10) | DONE in code. **Could not verify on prod today** | All three exist: `reports/urls.py` export routes, `ingestion/` and `grading/…/upload/`. Your notes say the AI was verified end to end on prod on 23 Dec. I did not log in |
| 12 | "AI-written or not, what you demo has to work." (G p10) | PARTIAL / could not verify | CI and E2E are green (E2E run 51462820643 on the v0.11.0 release PR). The live demo path was not exercised today, and there is no rehearsal record or backup video |
| 13 | "Useless features don't count… is it useful to the people using the system?" (G p10) | Judgement call | Every Tier 1 feature has a user rationale (spec §1.6). Ask POlaris and the redesign are the two a grader might question. Be ready to say who uses them and why |
| 14 | "Checkpoint 1: project presentation + report" (G p14) | DONE | `reports/POlaris-midterm-report.pdf`. Team sheet: "Nov 12th Progress Session: OK" |
| 15 | "Final: demo + hardcopy report… Tue 29 – Wed 30 Dec" (G p15; SY wk 15) | **MISSING** (not yet due) | No draft of either final report in the repo, in `reports/`, or in the Drive search. Board items S9-01 and S9-02 sit in "Sprint backlog" |
| 16 | "Bring your GitHub repository. Its URL goes at the top of your report." (G p15) | Format to apply | — |
| 17 | "One per course, in that course's 6-section format" (G p15) | MISSING | See section 2 |
| 18 | "No separate title page… team name, team members, GitHub repo URL." (G p16; RF p1) | Format to apply | The midterm report already uses this header. Reuse it |
| 19 | "All illustrations, graphs, charts and images must be 125% visible." (G p16; RF p1) | Format to apply, high risk with dense figures | The class diagram, ER diagram and contributor charts are dense. Each needs about half a page or more when printed |
| 20 | "All code snippets must be 125% visible." (G p16; RF p1) | Format to apply | The YAML in CSE 311 §5 is about 190 lines across 3 files. Print key excerpts large and put the full files in an appendix, or link them |
| 21 | "Print it… Bring the printed report with you on the day of your demo." (G p16; RF p1) | Logistics | Plan a print test (S10-03) |

### 1b. CSE 311 only (RF p1–2, G p17, SY)

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 311-1 | "Write a brief description of your project's punchline and key ingredient." (RF p1) | PARTIAL | Spec §1.2 and midterm report §1. Both need updating: they say "Claude" (the reader is now OpenAI `gpt-5.4-mini`) and "Sprint 6 planned" |
| 311-2 | "What tool did you use to first form & then manage your product backlog?" (RF p1) | PARTIAL, **honesty risk** | GitHub Project #2 "POlaris backlog": 70 items with fields for Sprint, Points, Tier, Owner and PR. **GraphQL: created 2026-12-23 21:23 UTC; all items created 23 Dec; private.** Spec §0.1 (9 Dec) says the board was "never set up", yet the midterm report says "from Sprint 4 on a GitHub Projects board". Only 1 repo issue exists (#12). The real backlog lived in spec Part 12 plus one PR per story |
| 311-3 | "How did you divide work…? State who carried out what explicitly!" (RF p1) | PARTIAL | Midterm Table 1, the board's Owner field and PR authors. Needs updating for Dec work: Fatmanur did #34–#41, #44, #48; Onur did #21–#33, #42, #43, #45–#47, #49–#62 |
| 311-4 | "How did you assess the difficulty of specific product features?" (RF p1) | DONE (text) | Midterm §2: planning poker, Fibonacci, reference stories. The midterm admits first-round votes weren't recorded early on. No poker records exist in the repo |
| 311-5 | "What was the time duration of your sprints?" (RF p1) | DONE | 1 week, Mon–Sun (`docs/process/velocity.md`, spec §9.1) |
| 311-6 | "How many sprints did you complete?" (RF p1) | PARTIAL | `velocity.md` covers Sprints 0–7 and has Sprint 8 "in progress". Sprints 8–10 are not recorded |
| 311-7 | "What was your team's velocity?" (RF p1) | PARTIAL | `velocity.md` gives an average of 22 for Sprints 0–3 and 12 for 0–7. `docs/process/velocity.png` **covers only Sprints 0–3**. By completion date, the board gives Sprint 8 = 31 (7 stories), Sprint 9 = 30 (8 Fatmanur stories, 14–20 Dec) and Sprint 10 = 3 (S7-06). The redesign (#54–#62), Ask POlaris (#45) and CD (#53) are **not on the board and not estimated** |
| 311-8 | "The contribution chart/graph of each team member (Contributors tab)" (RF p1) | MISSING (screenshot) | Data exists. GitHub stats on 24 Dec (default branch): OnurHaniffa 95 commits, +72,645/−3,257; Fatmaaa-Demir 78, +11,498/−2,041; ZeynepUygun05 **1**, +1,626/−0 (PR #4, 23 Oct). No AI co-author trailers in history (checked) |
| 311-9 | "The chart/graph of your code frequency (Insights tab)" (RF p2) | MISSING (screenshot) | The API returns 11 weeks. Weekly commits show the 9 Nov – 6 Dec gap (zero commits). Explain it, as `velocity.md` already does |
| 311-10 | "What type of a Git branching model did you use…?" (RF p2) | PARTIAL | Spec §9.6 (simplified Git Flow, with diagram). Real evidence: feature branches per story (#1–#61), release branches `release/v0.9.0`…`v0.11.0` into main (#43, #47, #50, #52, #62), tags v0.9.0–v0.11.0. Deviations you must own up to: **#39 and #40 merged feature→`main` directly**, then a main→develop sync (#41). Direct pushes to `develop` in Sprints 0–4 (`velocity.md` admits this). No hotfix branch was ever used. No GitHub Releases, only tags (`releases` API: 0) |
| 311-11 | "Discuss any separate { development / release / deployment } branches used." (RF p2) | PARTIAL | `develop` = integration. `release/*` = stabilisation. `main` = production, deployed by `cd.yml`. No staging environment (spec D14 and S2-08 cut) |
| 311-12 | "Share your GitHub Actions workflows YAML files for CI & CD pipelines." (RF p2) | DONE (files) | `.github/workflows/ci.yml` (lint, test with Postgres/Redis services, coverage summary, `check --deploy`); `cd.yml` (push to main → reusable CI → `railway up` → healthz smoke test); `e2e.yml` (nightly cron, release PRs, Playwright) |
| 311-13 | "Include a summary/synthesis of particular runs of your specific workflows." (RF p2) | PARTIAL | Raw material: 86 runs from 29 Oct to 23 Dec. CI on PRs: 63 success, 14 failure, 4 cancelled. Deliberate red run 40931885751 → green 40932428369 (with screenshots in `docs/process/sprint-00/`). E2E failed on v0.10.1 (51433102080), fixed and green on v0.10.2 (51434942180) and v0.11.0 (51462820643). CD has only 2 runs: 51441790182 (**manual dispatch from `develop`**) and 51463235488 (push to main, CI then deploy then healthz, all green; 1,835 passed, 93% coverage). No written synthesis exists yet. Spec §13.4 planned `docs/process/sprint-NN/runs.md`; never made |
| 311-14 | "Which principles and best practices from 'Getting Real'… specific book chapters" (RF p2) | PARTIAL, **honesty risk** | Spec §13.6 has a 19-row table with chapters. Several rows describe things that didn't happen (see Risk 6). Rows must be pruned to what you can prove |
| 311-15 | Lecture expectations (CICD p3–5): CI when code reaches `develop`; CD on master; feature branch per story | PARTIAL | CI runs on `pull_request` and `workflow_call` only, not on `push` to develop. Required checks plus "branch up to date" give the same guarantee for PR merges, but direct pushes skipped CI. CD on main: DONE |
| 311-16 | Lecture expectations (TDD p13–14, p11): tests first; "A full build is not considered successful unless all unit tests" pass | PARTIAL | Full suite in CI on every PR: DONE. Test-first is claimed for the engine (S1-06), but `velocity.md` says Sprint 1 code was merged **before** its tests (#4, then #6–#10). Say so honestly; the retro action is already written |
| 311-17 | Lecture expectations (Scrum p11–32; Agile Practices p9–12; Post-it p2): planning, daily scrum, review, retro, visible board | **MISSING as evidence** | Only `docs/process/sprint-00/README.md` exists. No retro notes, review recordings or board snapshots (the spec §9.5 checklist was never followed). Spec §9.1 promises async stand-ups in a `#standup` thread; I could not verify that this exists |
| 311-18 | Code review (spec §9.7 and DoD §9.2: "Reviewed and approved by another team member") | **MISSING** | `gh pr list`: **0 reviews and 0 comments on all 61 PRs.** Every PR was merged by its author. Branch protection requires 0 approvals. Not a quoted course requirement, but "teamwork" is CSE 311's stated focus (G p11), and your own spec promises reviews |

### 1c. CSE 321 only (G p18, G p14)

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 321-1 | "A brief description of your project's key features." (G p18 §1) | PARTIAL | Midterm CSE 321 §1. Needs the Dec features added |
| 321-2 | "Architecture diagram (databases, web apps, cache, notification services, 3rd-party integrations)" (G p18 §2) | PARTIAL | `docs/diagrams/architecture.png`, which has **dashed "planned" boxes** (midterm text). It needs redrawing as built: Celery worker plus beat in the web container, OpenAI (not Claude), CD from GitHub Actions, console email (the notification service is not live) |
| 321-3 | "class/object diagram" (G p18 §2) | PARTIAL | `classes.png` (15 core classes, Nov) and `classes-generated.*`. Missing since then: StudentLOScore, StudentPOScore, ExportJob, the assistant model, materialized views. Regenerate with `scripts/diagrams.sh` |
| 321-4 | "Data model diagram" (G p18 §3) | PARTIAL | `docs/diagrams/er.mmd/.png` is from spec §5.1 (Oct/Nov). Check it against the current 22 model classes |
| 321-5 | "each table's final rows, columns and raw size" (G p18 §3) | MISSING | The SQL is ready in spec §5.6. It has to be run on production (Railway), which I did not do |
| 321-6 | "star or snowflake, normalized or de-normalized" (G p18 §3) | MISSING (text) | Spec §5.5 has a star-schema discussion. The snapshot tables and materialized views (#37) are the denormalised part |
| 321-7 | "Index types, materialized views or cubes" (G p18 §4) | PARTIAL | B-tree indexes in `core`, `grading`, `catalog`, `scoring` and `assistant` models; partial unique index; `mv_course_po_coverage` and `mv_po_attainment` with `REFRESH CONCURRENTLY` (`apps/scoring/migrations/0002_materialized_views.py`). One `EXPLAIN ANALYZE` (PR #37 body: 1316 ms live vs 3.0 ms from the view). No EXPLAIN evidence for the other indexes (spec §5.6 asks for it) |
| 321-8 | "partitioning and replication" (G p18 §4) | MISSING (text) | Not built, by design. Spec §5.6 has the sizing arithmetic for "why we don't partition" and a read-replica design. Must be written up as discussion |
| 321-9 | "how you tolerate failures" (G p18 §4) | PARTIAL | Built: Celery retries (`scoring/tasks.py` with `acks_late` and backoff; `ingestion/tasks.py` with `max_retries`), idempotent export tasks, atomic transactions, healthz smoke test in CD. **Not built: nightly `pg_dump` backups and the restore drill** (S3-06 cut), although spec §5.6 still describes them. Railway's own backups: could not verify |
| 321-10 | "Where and how you used transactions, and their isolation level." (G p18 §5) | PARTIAL (strong material) | `docs/reports/cse321-notes.md` covers publish only. The code also has: `select_for_update` in `grading/services.py`, `catalog/services.py` (term close, enrol, PO-set activation), `outcomes/services.py` (weight grid), `ingestion/services.py` (apply) and `catalog/importers.py`; REPEATABLE READ in `apps/reports/snapshot.py` for exports; rollback test `test_crash_after_update_publishes_nothing` |
| 321-11 | "How you divided the work; which member carried out which task, stated explicitly." (G p18 §6) | PARTIAL | Same evidence as 311-3. The board puts S9-02 (this report) on Zeynep, who has no GitHub activity since 23 Oct |

---

## 2. Printed reports: what exists and what still has to be produced

### CSE 311 report (header plus 6 sections)

| Section | Already exists | Still to produce | Effort |
|---|---|---|---|
| Header | Midterm header | Same header; add the live URL | 5 min |
| 1 Punchline and backlog tool | Spec §1.2; midterm §1 | Rewrite the punchline around what shipped: syllabus→course setup (OpenAI), bulk upload, publish→profile updates. Describe the backlog **honestly**: formed as 70 user stories in spec Part 12, managed through one branch and PR per story, then gathered into GitHub Project #2 at the end. Make the board public or screenshot it (Board and Table views). Mention WhatsApp and calls only if true | 1 h |
| 2 Work and velocity | `velocity.md`, midterm Table 1, board Owner field, PR authors | (a) Add Sprint 8 (31), Sprint 9 (30) and Sprint 10 rows to `velocity.md`. (b) Decide whether the unestimated redesign, Ask POlaris and CD work counts, and say so. (c) Regenerate `velocity.png` for Sprints 0–10 (`scripts/figures.sh`). (d) Update the who-did-what table for December. (e) State sprints completed (11 numbered, 0–10, three of them paused) | 2–3 h |
| 3 GitHub activity | Live Insights pages | Screenshot Contributors (one chart per member) and Code frequency **on 27–28 Dec**, after the last merges. Add a short caption explaining the Nov gap and the commit split | 30 min |
| 4 Branching model | Spec §9.6 (diagram and table); real release PRs and tags | A git graph of what really happened: feature/* → develop, release/v0.9.0…v0.11.0 → main, tags. State the deviations: #39/#40 into main, early direct pushes, no hotfix, no staging, protection with 0 approvals | 1–1.5 h |
| 5 CI and CD | 3 YAML files; sprint-00 screenshots; run IDs above | Large excerpts of `ci.yml` and `cd.yml`. Short write-ups of 4–5 runs: the deliberate red→green (#11), one real failure and its fix, the E2E failure on v0.10.1 fixed in v0.10.2, the CD run 51463235488 (CI→deploy→healthz). Screenshot the run pages and the coverage summary | 1.5–2 h |
| 6 Getting Real | Spec §13.6 table | Keep 6–8 principles you can prove, each with a concrete artifact and a chapter. Candidates: Fix Time/Flex Scope (9 Dec re-plan cut list), Build Less / Start With No (cut list), Half Not Half-Assed, Race to Running Software (Railway prod 10 Nov), Embrace Constraints (3 people, one stack), Scale Later (#37 only when needed), Get Defensive (bulk upload dry run), Three State / Blank Slate. Spot-check chapter numbers against basecamp.com/gettingreal | 1.5 h |

### CSE 321 report (header plus 6 sections)

| Section | Already exists | Still to produce | Effort |
|---|---|---|---|
| 1 Introduction | Midterm §1, spec §1.2/§1.6 | Update with Dec features. Optionally add the brief's design-question answers (spec §1.5) | 45 min |
| 2 System design | `architecture.png`, `classes.png` | Redraw the architecture as built (no "planned" boxes; OpenAI; worker and beat; CD; console email). Regenerate the class diagram with the new models | 2 h |
| 3 Data model | `er.mmd`, spec §5.5 | Re-check the ER diagram. **Run the spec §5.6 table-size SQL on production** (exact `count(*)` too). Write the star/snowflake and normalised/denormalised answer (3NF core plus denormalised snapshots and views) | 1.5 h plus Railway access |
| 4 Scalability and fault tolerance | Index list, PR #37 EXPLAIN | Table of index types. 2–3 more EXPLAIN ANALYZE plans. Partitioning arithmetic and read-replica design labelled "not built, by design". Fault tolerance as built: retries, `acks_late`, idempotency, atomic publish, healthz. **Don't claim backups** unless you confirm Railway's | 2 h |
| 5 Consistency | `cse321-notes.md`, the code list in 321-10 | One table: operation, lock, isolation (READ COMMITTED + row locks; REPEATABLE READ for exports), proving test | 1 h |
| 6 Teamwork | Same as CSE 311 §2 | Explicit table per member | 30 min |

---

## 3. The demo

**What the PDFs ask for.** "Demo your final product" and "Bring your GitHub repository" (G p15). "What you demo has to work" (G p10). Only innovative, useful features lift the score above average (G p10, B p22). The examples given are a student-performance report, syllabus upload and bulk grade ingestion (G p10). CSE 311 focuses on process, testing and CI/CD; CSE 321 on data, architecture, scalability and consistency (G p11). Neither PDF gives a demo script or time limit.

| Demo element | App supports it? | Notes / risk |
|---|---|---|
| Head: terms, courses, offerings, enrolment CSV import | Yes (routes in `catalog/urls.py`) | Import "set-password emails" only reach the server log (`EMAIL_URL=consolemail://`). Use seeded accounts and don't demo invites |
| Instructor: LOs, assessments, both weight grids, mapping lint | Yes | — |
| **Syllabus upload → AI review → apply** (brief example) | Yes; reported verified on prod 23 Dec (18.5 s, $0.011) | Depends on the OpenAI key on Railway, on a shared $10 OpenAI credit. The default model was already retired once mid-project (#46). Check the credit balance on 28 Dec; keep a finished job ready to open |
| **Bulk grade upload with dry run** (brief example) | Yes (`seed/grades/messy.csv` and `.xlsx`) | Use the messy file to show the dry run catching errors |
| Publish → student PO profile updates (Elif 85.0 / 82.9) | Yes | Snapshot refresh runs in the worker. After any prod reseed, run `rebuild_scores` (your deployment note) |
| **Report on student performance** (brief example) | Yes: course and department PDF/Excel exports (#40); WeasyPrint libs in the Dockerfile | PDF rendering on prod: could not verify |
| Department dashboard: attainment, heat map, filters | Yes (#36–#39) | — |
| Audit history | Yes (#44) | — |
| CI/CD and tests (CSE 311 angle) | Yes: Actions page, CD run, 1,835 tests, 93% coverage | Have the run pages open in tabs |
| Data angle (CSE 321): materialized views, transactions | Yes in code | Prepare one slide or terminal view: `rebuild_scores --check`, an EXPLAIN plan |

**Gaps in demo preparation (none verified to exist):**
- The demo script in spec §13.3 is stale. It shows an "eval accuracy table" (S5-05 cut), "staging" and "Claude", and `velocity.md` says it "gets rewritten in Sprint 9". Not rewritten.
- Production demo dataset state: could not verify.
- No backup video, no persona login cards, no rehearsal record.
- You take the project in only one of the two courses. In the other course, Fatmanur and Zeynep must be able to demo and answer questions on the parts Onur built (AI reader, CD, bulk upload). The board shows no handover beyond the 9 Dec roadmap.

---

## 4. Points at risk, ranked by likely loss

1. **Neither final report exists, and each is a large share of the 40% project grade.** Both board items (S9-01, S9-02) are untouched. Spec §0.1a had drafts due 20 Dec. *Fix:* start CSE 311 today from the sources in section 2. Split the work now (for example Fatmanur takes CSE 321 §§3–5, where she built #37/#38). Aim for full drafts on 27 Dec, a print test on 28 Dec. *Effort:* about 8–10 h per report, figures included.

2. **CSE 321 report depends on the teammate with no activity since 23 Oct; the contribution charts will show it.** Zeynep: 1 commit and 0 PRs since #4. The board assigns her S9-02. Both reports require "who carried out what, explicitly", and §3 prints the contributor charts. *Fix:* confirm by 25 Dec whether she will deliver the CSE 321 draft; if not, reassign. Write each member's contribution factually. Don't inflate it, and don't hide it. Give her a concrete demo part only if she will rehearse it. *Effort:* one conversation, plus about 30 min of table writing.

3. **Process-evidence honesty and consistency (the backlog board, velocity), which is CSE 311's core focus.** The board was created 23 Dec, is private, and every item's `createdAt` is 23 Dec. The midterm said "from Sprint 4 on a GitHub Projects board". The board's Sprint field is the *planned* sprint (for example S7-01 shows "Sprint 7" but merged 19 Dec). `velocity.md` stops at "Sprint 8 in progress", and the chart covers only Sprints 0–3. A grader who opens the board, or asks, sees a reconstruction. *Fix:* in §1, describe the board as consolidated from the spec backlog at the end. Make it public or screenshot it. Add a "Completed in" field or note. Finish `velocity.md` for Sprints 8–10 and regenerate the chart. Put the redesign, Ask POlaris and CD on the board with honest estimates, or say they were unestimated. *Effort:* 2–3 h.

4. **No code review on any of the 61 PRs, plus branching deviations.** 0 reviews and 0 comments; all PRs self-merged; protection requires 0 approvals. #39/#40 merged feature→main. CD was dispatched once from `develop` (run 51441790182). Early direct pushes to develop. *Fix:* can't be undone. Own it in §4/§2 in one honest paragraph (team size, timing, CI as the gate). If any PR lands before the demo, have a teammate review it. *Effort:* 30 min of writing.

5. **No Scrum ceremony evidence (reviews, retros, stand-ups), which the lectures stress (Scrum p25–32, Agile Practices p9–12).** Only `docs/process/sprint-00/` exists. *Fix:* in §2, describe what the team actually did (meetings, chat, the 9 Dec re-plan as a real sprint-planning and retro moment, the "tests in the same PR" retro action). If chat logs or call notes exist, screenshot one. Do not fabricate retros. *Effort:* 1 h.

6. **Getting Real section built from a table that overclaims.** Spec §13.6 claims "Staging live in Sprint 2", "A visible release tag every Sunday" (first tag 20 Dec), "async written stand-ups" in a thread, a `tech-debt` label, "the extraction eval on real syllabi" (cut), and "Wireframes (§8.4)". The spec itself says "Delete rows that turned out not to be true". *Fix:* keep only provable rows, each with an artifact (PR, cut list, screenshot), and check chapter titles against the online book. *Effort:* 1.5 h.

7. **Live demo fragility.** The AI depends on a shared $10 OpenAI credit and a model that has already been retired once. The prod dataset state is unverified. The demo script is stale. There is no backup video. In the course you're not taking, teammates must run it. *Fix:* on 28 Dec, check the credit and run one syllabus read on prod. Reseed and run `rebuild_scores`, then freeze prod (no merges to main after that: CD auto-deploys). Rewrite the §13.3 script without the cut items. Record a 5–8 min backup video. Rehearse once with both teammates. *Effort:* 3–4 h.

8. **CSE 321 technical gaps that need numbers or redrawn figures.** The architecture figure still has "planned" dashed boxes and says Claude. The class/ER diagrams predate the snapshot and export models. Table rows, columns and sizes have not been measured on prod. There is only one EXPLAIN. Spec §5.6 claims backups that were never built. *Fix:* redraw and regenerate (`scripts/figures.sh`, `scripts/diagrams.sh`); run the §5.6 SQL on prod; add 2–3 EXPLAIN plans; drop the backup claim unless Railway backups are confirmed. *Effort:* 4–5 h.

9. **Format rules that cost easy points.** 125% visibility for figures and code, no title page, header line, one report per course, printed. The contributor and YAML screenshots will be too small at default sizes. *Fix:* give one figure per half page at least, enlarge code excerpts, do a print test. *Effort:* 1 h.

10. **Stale public repo docs a grader may open from the URL at the top of the report.** README has no live URL, feature list or screenshots. Spec Part 0 (dated 9 Dec) says "Backlog in GitHub Projects ❌ never set up", "no CD workflow yet" and "Production still runs the 12 Nov code". There are no GitHub Releases, only tags. S10-04 (v1.0.0, README) is open. *Fix:* update spec §0.1, add 10 lines plus screenshots to the README, and create GitHub Releases from the tags. Releases notify watchers (your teammates), so ask first. *Effort:* 1 h.

11. **Low: the Getting Real reading-session entry in the instructor's sheet.** In the "Session 1 snapshot" tab, the team row is named "Ankara" (same three members). Its slide link is identical to the one in the StraitAI row. This likely affects participation (10%, SY p1), not the project grade. *Fix:* check that the deck at that link is POlaris's. Ask the TA only if it isn't. *Effort:* 5 min.

**Contribution balance.** Neither PDF assigns individual marks. Both reports must state each member's work explicitly (RF p1 §2; G p18 §6), and CSE 311 §3 prints the per-member contributor charts. On the board, done points are Onur 75, Fatmanur 64, "Zeynep + Onur" 23. In commits, Zeynep has 1 of 174 on the default branch. Expect questions at the demo. Answer them with the factual table, not with framing.
