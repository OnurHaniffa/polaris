**CSE 311 Software Engineering · POlaris** · Onur Mohamed Haniffa, Fatmanur Demir, Zeynep Uygun
GitHub: https://github.com/OnurHaniffa/polaris · Live: https://web-production-153e9.up.railway.app

## 1. Punchline, key ingredient and backlog tool

**Punchline.** Upload a syllabus and get a course ready for Program Outcome (PO) tracking. Publish grades, and every student’s PO profile updates itself.

**Key ingredient.** A small, tested scoring engine that the scores go through, fed by an AI syllabus reader that turns a syllabus into learning outcomes, assessments and weights. The instructor reviews everything before it is saved.

**Backlog tool.** We wrote the backlog as user stories in the project specification in our repository, each with a point estimate, and worked through GitHub with a branch and pull request per story. The GitHub Projects board (“POlaris backlog”, 70 items with Sprint, Points, Tier, Owner and PR fields) was consolidated from that backlog and the pull request history on 23 December, so its items carry that date.

> TODO: two screenshots of the board (board view and table view).

## 2. Who did what, difficulty, sprints and velocity

| Member | What they carried out | Main pull requests (merge commits on develop) |
|---|---|---|
| Onur | Project specification and build guide, repository, CI, Docker and Railway deployment; design system, login and navigation; course setup, weight grids, grade sheet, mapping checks, password reset; bulk grade upload; AI syllabus reader; Ask POlaris assistant; CD pipeline; UI redesign; diagrams | 31: #21, #22, #23, #24, #25, #26, #27, #28, #29, #30, #31, #32, #33, #42, #45, #46, #49, #51, #53, #54, #55, #56, #57, #58, #59, #60, #61, #63, #71, #72, #73 |
| Fatmanur | Roles and permissions; publishing grades; student PO profile; course results; department overview; enrollment CSV import; demo data; coverage heat map, score snapshots, attainment, filters, exports, audit history viewer, end-to-end tests, accessibility pass; setup cloning, PO transcript, reminder emails | 21: #5, #15, #16, #17, #18, #19, #20, #34, #35, #36, #37, #38, #39, #40, #44, #48, #64, #65, #66, #67, #68 |
| Zeynep | Data model and migrations, the department’s 11 program outcomes, scoring engine and data loaders, first demo data; teaching assistants, syllabus import from OBS, language switcher, program switching, Sentry wiring, fixes from the final review, CSE 321 report draft | 2: #4, #70 |

Pull requests are attributed to the author of most of their commits. Line counts are not used, because generated documents and migrations distort them.

**Difficulty assessment.** We estimated in story points with planning poker on a Fibonacci scale (1, 2, 3, 5, 8; anything bigger is split). When votes were far apart, the highest and lowest explained before a second vote. Reference stories kept the scale stable: an admin page is a 1, a simple form a 2, an interactive grid a 5. First-round votes were not recorded in the early sprints.

> TODO: one real example of a disagreement (cards shown, final value, real effort). Delete this note if nobody remembers one.

**Sprints.** One week each, Monday to Sunday. Sprint 0 was a three-day setup sprint, followed by Sprints 1 to 10; Sprint 10 is the freeze week.

**Velocity.** A story counts in the sprint in which it was merged with its tests passing; unfinished stories count zero.

![Velocity](figures/s2-velocity.png)

Across Sprints 0–9 we completed 159 points, about 16 per sprint. Sprints 0–3 averaged 22. Sprint 1 looks empty because code was merged before its tests; since then tests go in the same pull request as the code. Nothing was merged in Sprints 5–7 because of midterms and other courses. Work resumed on 9 December with a re-plan that cut the remaining backlog to about 38 points; some cut stories were later completed. Sprint 8–10 figures come from the board; unestimated work (redesign, Ask POlaris, CD pipeline) is not counted.

## 3. Contributors and code frequency

> TODO: screenshot Insights → Contributors (each member) after the last merge.

> TODO: screenshot Insights → Code frequency.

The gap from mid-November to early December is the pause described in Section 2. Contribution is uneven: most commits are by two members, and Zeynep’s work is concentrated in the Sprint 1 domain code (pull request #4) and the Sprint 9 features at the end (pull request #70).

## 4. Branching model

We used a simplified Git Flow.

![Branching model](figures/s4-branching.png)

- **Development:** `develop` is the integration branch. Stories are built on `feature/*` branches and merged by pull request.
- **Release:** `release/v0.9.0` to `release/v0.11.0` were merged into `main` (pull requests #43, #47, #50, #52, #62) and tagged v0.9.0 to v0.11.0.
- **Deployment:** `main` is production. A push to `main` starts the CD workflow. We had no staging environment.
- **Protection:** `develop` and `main` require the `lint`, `test` and `deploy-check` checks and a pull request.

**Where we deviated.** Some early work was pushed straight to `develop`. Pull requests #39 and #40 went from a feature branch directly to `main`. We never needed a hotfix branch. Branch protection required no approvals, and as of 24 December no pull request had a recorded review: authors merged their own work, with CI as the gate.

## 5. CI/CD with GitHub Actions

### CI workflow (`.github/workflows/ci.yml`)

<!-- include: .github/workflows/ci.yml -->

### CD workflow (`.github/workflows/cd.yml`)

<!-- include: .github/workflows/cd.yml -->

### Particular runs

From 29 October to 23 December, 81 CI runs: 63 succeeded, 14 failed, 4 were cancelled.

| Run | What happened |
|---|---|
| [40931885751](https://github.com/OnurHaniffa/polaris/actions/runs/40931885751) | A deliberate failure on pull request #11: `test_healthz` expected 201, so `test` failed and the merge was blocked. |
| [40932428369](https://github.com/OnurHaniffa/polaris/actions/runs/40932428369) | The same pull request after the revert: all three checks passed. |
| [51433102080](https://github.com/OnurHaniffa/polaris/actions/runs/51433102080) | The browser tests on release v0.10.1 failed: the assistant button covered another control. Fixed before the next release. |
| [51463235488](https://github.com/OnurHaniffa/polaris/actions/runs/51463235488) | A push to `main`: CI (1,835 tests, 93% coverage), deploy to Railway, then `/healthz` answered 200. |

![Failed CI run](../../process/sprint-00/ci-red-run.png)

![Passing CI run](../../process/sprint-00/ci-green-run.png)

## 6. Getting Real principles

Chapters follow the online edition at basecamp.com/gettingreal.

| Principle and chapter | What it looked like in POlaris |
|---|---|
| *Fix Time and Budget, Flex Scope* (Ch. 2) | The demo date stayed fixed. On 9 December we cut scope instead (recorded in `docs/process/velocity.md`). |
| *Build Less* (Ch. 2) | The specification lists non-goals we decided not to build. |
| *Embrace Constraints* (Ch. 3) | Three people: one Django application with server-rendered pages and HTMX, no separate frontend. |
| *Scale Later* (Ch. 4) | Scores were first computed on request; precomputed tables and materialized views came later (#37). |
| *Race to Running Software* (Ch. 6) | The application was in production on Railway on 10 November, long before feature complete. |
| *Three State Solution* and *The Blank Slate* (Ch. 9) | An empty course explains what to do first and offers a button for it. |
| *Get Defensive* (Ch. 9) | Bulk grade upload shows a preview with errors before anything is written. |

**Reading the book critically.** Chapter 11 (*There’s Nothing Functional about a Functional Spec*) warns against large up-front specifications. We wrote one anyway, mostly decisions and acceptance criteria, kept in the repository. The warning proved partly right: by December some of it described things we had cut or changed, such as a different AI provider.
