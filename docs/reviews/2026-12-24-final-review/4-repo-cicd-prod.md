# Audit 4: repo, CI/CD, board, contributions, production (read-only, 24 Dec 2026)

Numbers the report can cite
- CI/E2E/CD runs (last 100 listed, 86 exist, 29 Oct to 23 Dec): CI 81 runs = 63 success, 14 failure, 4 cancelled (77.8% raw; 81.8% of 77 non-cancelled; the last 12 CI runs on the release path are green). E2E 3 runs: 2 pass, 1 fail. CD 2 runs, 2 success.
- 61 PRs merged (54 into develop, 7 into main); authors Onur 43, Fatmanur 17, Zeynep 1. 0 formal PR reviews recorded.
- 5 version tags (v0.9.0, v0.10.0, v0.10.1, v0.10.2, v0.11.0), 0 GitHub Releases, 5 release PRs develop-to-main (#43, #47, #50, #52, #62).
- 2 production deploys via CD (21:25 manual, 23:25 push to main on 23 Dec; deploy step ~53 s, smoke test "healthz 200 after 10s").
- Commits on develop (no merges): 174 (Oct 25, Nov 52, Dec 97). Lines added: Onur ~72k (includes generated docs/build guides), Fatmanur ~11.5k, Zeynep ~1.6k.
- Board: 70 items = 48 Done, 15 Cut, 6 Sprint backlog, 1 In progress. 0 items missing Points/Sprint/Tier. 19 missing Owner.
- Production: /healthz 200, ~0.4 s warm (2.5 s first cold request), HTTP/2, TLS verifies, HTTP redirects 301 to HTTPS.

## 1. Repo hygiene

High
- No LICENSE file (`ls LICENSE*` no match; GitHub API license null) on a public repo. Fix: add LICENSE (MIT, or "All rights reserved, coursework" note in README).

Medium
- Spec and docs still say Claude in the headline places while the app uses OpenAI. SPEC line 11 Stack row "Claude API"; line 130 D12 "Claude model: claude-opus-5-5"; line 690 tech table "Anthropic Python SDK + Claude"; line 246 integrations; diagrams `docs/diagrams/source/build_figures.py:268` "Claude API"; checkpoint deck/report scripts. There is a banner at line 2202 and §7.5 is updated, so it is documented, but a grader skimming the top table sees the wrong provider. Fix: change line 11, D12 (append "superseded 10 Dec by OpenAI gpt-5.4-mini"), line 690, and the figure label; regenerate `docs/diagrams`.
- Spec status line 69 is stale: "Production runs v0.9.0 (21 Dec); still needs OPENAI_API_KEY on Railway" while prod is v0.11.0 (CD 23 Dec) and the AI was verified on prod. Line 68 still shows Sprint 8 "in progress". Fix: update both lines.
- README is thin (37 lines, no features list, no architecture, no live URL, no CI/CD or branching description, no link to velocity/board). It does not say Claude (good: only OPENAI_API_KEY), but a grader landing on the repo page learns little. Fix: add a short "Live demo", "Features", "Branching model and CI/CD" and "Process evidence" (links to docs/process/velocity.md, board, workflows) section.
- 12 stale remote branches fully merged into develop and never deleted: ci/cd-railway, feature/S7-06-e2e, fix/grade-sheet-and-heatmap, fix/launcher-covers-buttons, redesign/1-fixes..7-sweep, redesign/frame, release/v0.10.1, v0.10.2, v0.11.0 (`git branch -r --merged origin/develop`). Fix: delete after the final release (owner's call; I did not touch them). Enable "Automatically delete head branches" in repo settings.
- Open issue #12 "S0-06: sign off decisions D1-D15" (since 29 Oct) still open while the board marks S0-06 as owner-less. No open PRs. Fix: close or comment it with the sign-off evidence.

Low
- No secrets found in history by location: `SECRET_KEY=` appears in the Dockerfile (1fffc01), .env.example (cd7b309), docs/build guides and the spec: these are placeholders/build-time dummies (values not printed or checked beyond pattern; worth one glance that the Dockerfile value is a dummy). `OPENAI_API_KEY=` appears in the spec and pyproject-related docs commit (0c18124, d04a657) as documentation. No `sk-` + 20 chars token found anywhere. `RAILWAY_TOKEN` appears only as `secrets.RAILWAY_TOKEN` reference in cd.yml.
- .gitignore covers .env, media/, staticfiles/, screens/, __pycache__/, .DS_Store. `git ls-files` shows none of media, staticfiles, screens, pycache or .env tracked. Largest tracked files: docs/diagrams/classes-generated.png 1.1 MB, checkpoint pptx 360 KB; fine. Note the working directory has local `__pycache__`, `media`, `staticfiles`, `screens` dirs but they are ignored.
- Old checkpoint-era material (docs/checkpoint build scripts) still says "Claude API planned". Historic; leave or add a note.
- No TODO/FIXME in apps/, config/, templates/, e2e/, scripts/ (grep clean).
- Local clone is on branch release/v0.11.0 (tracks origin), not main: harmless, but `git checkout main` before presenting.

## 2. Branching model evidence

Good
- Tags exist for every version and all are on main (`git merge-base --is-ancestor`). Release PRs from release/* into main: #43, #47, #50, #52, #62; main first-parent history is merges only. develop contains 58 merge commits. Branch names are consistent (feature/S7-02-..., release/vX, fix/, redesign/).
- develop and main both protected: required checks lint, test, deploy-check (strict/up-to-date), PR required (0 approvals), stale reviews dismissed, conversation resolution required, force push and deletion blocked.

High
- Zero GitHub Releases (`gh release list` empty) and tags are lightweight (not annotated), so there are no release notes attached to versions. A grader looking at the Releases tab sees nothing. Fix (owner action, not done): for each tag `gh release create vX --notes-from-tag` or `--generate-notes`; at minimum v0.9.0 to v0.11.0 and later v1.0.0.

Medium
- enforce_admins=false and required approvals=0: the admin can bypass and nobody has to review. The velocity doc admits early stories were pushed straight to develop. Zero recorded PR reviews across 61 PRs, so "reviewed by a teammate" in the Definition of Done has no evidence. Fix: have Fatmanur/Zeynep approve open and upcoming PRs (including the v1.0.0 release PR) and set approvals to 1 if feasible; otherwise state honestly in the report that single-maintainer merges were the practice.
- Two feature PRs (#39, #40) merged straight to main on 19-20 Dec, outside the feature, develop, release, main flow, before the v0.9.0 release PR. Early history (Oct-Nov, before #1 on develop) also has direct pushes. Explain in the report as the pre-9-Dec phase.

## 3. CI/CD

Workflows read: ci.yml (PR + workflow_call: lint with ruff check and format --check; test with Postgres 17 and Redis services, `manage.py check`, `makemigrations --check --dry-run`, pytest with coverage, coverage summary on run page, artifact upload; deploy-check running `check --deploy --fail-level WARNING` under prod settings), e2e.yml (nightly cron + manual + PR to main: Playwright/Chromium, traces kept on failure), cd.yml (push to main runs CI via workflow_call, then `railway up` with CLI pinned @4.27.5, environment `production`, smoke test polling /healthz up to 5 min). This is a strong, correct setup: lock-file install (`uv sync --locked`), concurrency groups, no cancellation of deploys, secret exists (RAILWAY_TOKEN) and is checked before use.

Medium
- E2E failed on the release/v0.10.1 PR (run 51433102080, 23 Dec): "Ask POlaris launch button intercepts pointer events" (1 failed, 2 passed). Later runs passed (v0.10.2, v0.11.0), so it was fixed, but it is a visible red run. Pass-rate story: show it as "E2E caught a real UI overlap before release" (also matches branch fix/launcher-covers-buttons).
- 14 failed CI runs over the project (most Oct/Nov setup or lint, plus Dec 19-21 on 5 feature branches). These are on feature branches, never merged red thanks to required checks. Present as the gate working; CI screenshots already in docs/process/sprint-00 (ci-red-run.png, ci-green-run.png).
- Smoke test weakness: it only checks /healthz returns 200 after `railway up --ci` returns; it does not verify the new version is the one answering (the old container could still answer 200 during rollover) and does not check a real page (e.g. /login/ contains expected text) or a version string. It does fail correctly (exit 1 with ::error:: after 30 tries) if the site is down, but I could not exercise a bad deploy (read-only), so "fails on bad deploy" is verified by reading only. Fix: expose the git SHA/version in /healthz JSON (e.g. RAILWAY_GIT_COMMIT_SHA) and have the smoke test compare it to $GITHUB_SHA; also curl `/login/` and grep for "POlaris".

Low
- Actions pinned to major/minor tags (checkout@v7, setup-uv@v10.3.3, upload-artifact@v7), not commit SHAs. Acceptable for coursework; mention as known trade-off. Dependency cache: setup-uv's built-in cache is not explicitly enabled in the workflow (`enable-cache` not set); no pip/uv cache config. Playwright browsers reinstalled each run. Fix (optional): `with: enable-cache: true`.
- Only 2 CD runs exist, so deploy history is short; the 21:25 manual run was `workflow_dispatch`. Environment `production` exists (GitHub Deployments view). Latest CD log excerpt: `Deploy complete` then `healthz 200 after 10s`.
- No docker-build job (comment says it returns with the Dockerfile; the Dockerfile exists now). Fix: delete the stale comment or add the job.
- No coverage gate (coverage reported, no `--cov-fail-under`). Optional.

## 4. Board (user OnurHaniffa, project 2, private)

High
- The project is PRIVATE (`public:false`). The professor cannot see backlog/sprints unless invited. Fix (owner's decision, not changed): make the project public or add the professor as a viewer, and/or export a board snapshot (PDF/screenshots) into docs/process for the report.

Medium
- 19 of 70 items have no Owner: all 15 Cut stories plus S0-06, S2-08, S3-06, S4-05 etc. (list: S0-06, S2-08, S3-06, S4-05, S5-05, S6-04, S7-07, S8-01, S8-03, S8-04, S9-03..S9-07, S10-01..S10-04). Notably S10-01..04 (the freeze-week stories, still Sprint backlog) are unowned. Fix: assign owners, or set Cut items' Owner to "Cut" intentionally.
- 10 Done items have no PR link: S2-01, S2-03, S2-04, S2-05, S2-06, S2-07, S2-09, S4-01, S4-02, S5-01. Matches the velocity doc's admission (pushed straight to develop, Sprints 0-4). Fix: add the merge commit/PR number where one exists, or put "direct push, see commit" in the PR field so it is explicit.
- Board vs velocity.md differ by design but will confuse a reader: board attributes points to the planned sprint (e.g. Sprint 2: 26 done of 31) while velocity.md counts by merge date (Sprint 2: 65, Sprint 1: 6). velocity.md also ends at Sprint 8 "in progress" with no rows for Sprints 8, 9, 10 and no final average. Fix: add Sprint 8/9 completed numbers and a closing line; say in one sentence on the board description which counting rule the board uses.
- Owner distribution vs git evidence: board owner counts Onur 25, Fatmanur 17, "Zeynep + Onur" 8, Zeynep 1 (+19 none), but Zeynep has 1 PR and 1 commit (7a783ad, 23 Oct, +1626 lines). The "Zeynep + Onur" attribution is not backed by her commits/PRs/reviews.

Counts
- Status: Done 48, Cut 15, Sprint backlog 6, In progress 1.
- Sprint items: S0 6, S1 10, S2 9, S3 8, S4 3, S5 2, S6 2, S7 6, S8 10, S9 10, S10 4. Points planned per sprint 12/28/31/28/8/5/8/18/41/33/8; done 9/28/26/26/6/3/5/16/31/12/0.
- Tier: Baseline 24, Tier 1 18, Chore 12, Tier 2 9, Report 7.
- Cut = 15 stories: honest scope management; make sure the report ties them to the 9 Dec re-plan.

## 5. Contributions

High
- Lopsided: GitHub stats Onur 95 commits / ~72.6k additions, Fatmanur 78 / ~11.5k, Zeynep 1 / ~1.6k. Git identities are split (Onur: "OnurHaniffa" 86 + "Onur Haniffa" 52 under one email; Fatmanur: "fatmaaa-demir" 79 + "fatmanur" 18 via a noreply address that GitHub may not attribute), so shortlog totals differ from the API (git shortlog on all refs: Onur 138, Fatmanur 97, Zeynep 2). Fix: add a `.mailmap` mapping the aliases so `git shortlog` is clean; Fatmanur's 18 noreply-address commits may not credit her profile.
- Zeynep's work is almost invisible in git (1 commit, 1 PR, 0 reviews) while the board credits her with 9 items. Fix before grading: link her real contributions (docs, testing, report sections, presentation) in the report and add evidence to the board PR field; have her review/approve some release PRs; otherwise state the actual split plainly.

Medium
- Zero PR reviews or comments on any of the 61 PRs, so teamwork/review evidence relies on authorship alone. Fix: see section 2.
- Onur's line count is inflated by generated docs (docs/build guides, figures, deck scripts); cite commits and merged PRs, not lines.

## 6. Production (anonymous, GET/HEAD only, no login or forms)

Good
- /healthz 200; / returns 302 to /login/?next=/; /login/ 200 (/accounts/login/ is 404, not a bug); /admin/ redirects to /admin/login/ (exposed at the default path, requires auth). Unknown path returns a plain "Not Found" page, no Django debug page (DEBUG off). Plain-HTTP requests 301 to HTTPS. HTTP/2, cert verifies (ssl_verify_result 0).
- Headers: HSTS present, X-Frame-Options DENY, X-Content-Type-Options nosniff, Referrer-Policy same-origin, COOP same-origin. CSRF cookie has Secure and SameSite=Lax. Login page `Cache-Control: no-store, private`.
- Static files: hashed names (WhiteNoise), `cache-control: max-age=315360000, public, immutable`, gzip, etag. /media/ and /robots.txt 404.
- Timing: /healthz 0.40-0.47 s warm (first request 2.5 s, cold start); / 0.35 s; login 0.35 s.

Medium
- HSTS is only `max-age=3600; includeSubDomains` (1 hour). Fine for a demo, but weak; Django `check --deploy` warns (W004 only below 1 year?) and CI uses `--fail-level WARNING` so this was likely set deliberately. Fix: raise to 31536000 after the final demo, once sure about HTTPS. Do not add `preload`.
- No Content-Security-Policy header. Fix (optional, risky 2 days before): django-csp in report-only mode, or mention as future work.
- csrftoken cookie is not HttpOnly (Django default; needed for HTMX/JS), expected. The session cookie could not be observed anonymously (not set before login), so Secure/HttpOnly on sessionid is unverified; check `SESSION_COOKIE_SECURE` in config/settings/prod.py.

Low
- 404 page is unstyled bare HTML (no app template). Add templates/404.html and 500.html for polish.
- /admin/ is on the default path; fine with auth, optionally move it.
- Cold start 2.5 s on first hit: hit /healthz before the demo to warm the service.

## Priority list for the next two days
1. Make the board visible to the professor (public or invite) and add Owners to the 19 unowned items (esp. S10-01..04).
2. Create GitHub Releases for v0.9.0-v0.11.0 (and v1.0.0) with notes.
3. Add LICENSE; fix spec lines 11, 130, 690, 68-69; extend README (live URL, CI/CD, branching, process links).
4. Get at least a few real PR reviews/approvals (Fatmanur, Zeynep) on the v1.0.0 release PR; add .mailmap.
5. Update velocity.md with Sprints 8-9 and a closing average; close issue #12; delete merged branches after the final release.
