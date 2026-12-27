# Screenshots

These come from the Playwright `screens` tests (`e2e/test_screens.py`), which
run against a local test database filled with made-up demo data. They show
what the pages look like, not production records.

The desktop captures use a 1440 CSS-pixel viewport and the mobile capture a
390 CSS-pixel viewport, both at the browser's default zoom.

Desktop:

- `grade-sheet.png` — grade entry with published and draft assessments.
- `syllabus-review.png` — syllabus review draft, with the warning that the
  course already has grades.
- `student-profile.png` — student PO scores, threshold chart, and courses.
- `department.png` — department filters, KPIs, PO table, heat map, and cohort
  attainment.

Mobile:

- `student-profile-mobile-390.png` — the student profile at 390 CSS pixels.

To take them again, run `uv run pytest -m screens -k <page>`. The test writes
every page in both themes and both widths to the git-ignored `screens/`
folder; the five images here were copied from there.
