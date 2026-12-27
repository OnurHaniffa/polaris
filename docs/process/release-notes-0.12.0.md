# POlaris v0.12.0 release notes

Changes since v0.11.0 (23 December 2026). Production:
<https://web-production-153e9.up.railway.app>.

## New features

- **Clone last term's setup** (#65). An empty course setup page offers "Copy
  last term's setup". It copies the learning outcomes, the assessments
  (without due dates or published state) and both weight grids from another
  offering of the same course. Grades are never copied.
- **PO transcript PDF** (#66). Students can download a PO transcript with a
  verification code. The public `/verify/<code>/` page shows the scores as they
  were when the transcript was issued.
- **Completion reminders** (#67). The head sets a completion deadline per term.
  From the next day, instructors with incomplete courses get one email each
  morning at 08:00 (a Celery beat job), with a one-click opt-out. On production
  these emails go to the server log, because email uses the console backend.
- **Teaching assistants** (#70). An instructor or head can add an assistant to a
  course offering by email. Assistants enter draft grades for that offering;
  they can't publish or change the setup.
- **Syllabus import from OBS** (#70). Instead of uploading a file, an
  instructor can paste the link of the course's public page on
  `obs.acibadem.edu.tr`. The page text goes through the same syllabus reader and
  review screen.
- **Language switcher** (#70, #71). English and Turkish. The site stays in
  English unless Turkish is picked in the switcher; it no longer follows the
  browser's language.
- **Program switching** (#70). A head who belongs to more than one program can
  switch between them, and the department pages follow the chosen program.
  `seed_demo --with-bme` adds a fictional Biomedical Engineering program to try
  this locally. Production has only CSE.
- **Sentry** (#70). Production settings report errors to Sentry when
  `SENTRY_DSN` is set.

## Improvements and fixes

- Accessibility and performance pass on the five key pages (#64): skip link,
  visible focus, reduced motion, deferred scripts, Chart.js loaded only on the
  student profile. An axe-core check runs on key pages in the nightly browser
  tests, and query budgets guard the heavy pages.
- Scores refresh after an enrollment import (#70), and for every student when
  a term is opened (#70, #72).
- A grade upload mapped to a deleted assessment is rejected, and syllabus apply
  is hidden once the course has grades (#70).
- Program outcomes are listed in numeric order (#70).
- Drilling down from the department dashboard keeps its filters (#70).
- The uptime check (`.github/workflows/uptime.yml`, every 15 minutes) now
  checks the Railway production URL (#70, #71).
- Follow-up fixes from the review of #70 (#72): an OBS import job always ends
  (failed, or handed to the syllabus reader with its normal retries); OBS
  imports count toward the 10-a-day limit and are audited; head pages follow
  the program switcher only in programs where the user is head; a few 500
  errors on bad input are now 404s.

## Documentation

- Final review notes before the demo (#63).
- CSE 311 report, first draft (#68).
- CSE 321 report draft and the SQL scripts in `docs/reports/cse321/sql/` (#70).

## For developers and deployment

- New migrations: `catalog` 0003 and 0004, `ingestion` 0002, `reports` 0002
  and 0003. `scripts/start.sh` applies them when the container starts.
- New packages: `httpx`, `sentry-sdk`, `polib`.
- Tests: 2,056 passed, 92.22% coverage (CI run 52149629071), plus the nightly browser tests.

## Known limitations

- Turkish is partial: only a few pages are translated, and the official Turkish
  PO wording is not loaded, so PO text falls back to English.
- OBS import depends on the OBS site being up. When it is down, upload the
  syllabus PDF instead.
- Password-reset and reminder emails only reach the server log on production
  (console email backend).
- Sentry is off on production because no `SENTRY_DSN` is set.
