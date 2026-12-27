# Section 4 Evidence — Indexes, Views and Recovery

This file lists the evidence for Section 4 of the CSE 321 report: what is
already in the repository, and what still has to be measured. The scripts in
`sql/` only read, or change the schema inside a transaction that is rolled
back.

## In the repository

- Materialized-view definitions and their unique indexes are in
  `apps/scoring/migrations/0002_materialized_views.py`.
- Score snapshots are written by `apps/scoring/snapshots.py` and refreshed by
  the task in `apps/scoring/tasks.py`; the scoring tests cover both.
- `rebuild_scores --check` compares the stored cumulative PO scores with a
  fresh engine run and writes nothing.
- `sql/table_sizes.sql`: rows, columns and sizes of every table and
  materialized view.
- `sql/idx_grade_enrollment.sql`: the grade lookup plan with and without an
  index on `grading_grade.enrollment_id`. The table has two identical indexes
  on that column (`grade_enrollment_idx` and Django's foreign-key index
  `grading_grade_enrollment_id_8fc240c9`), so the script drops both inside a
  transaction and rolls back. `DROP INDEX` holds an exclusive lock on
  `grading_grade` until the rollback; the script sets a 2-second
  `lock_timeout`.
- `sql/partitioning_sketch.sql`: a partitioned copy of `grading_grade` by
  term, filled from the live table, with a pruning `EXPLAIN`. Rolled back.

All three scripts were run against a freshly migrated, empty local database to
check that they run without errors. That run is not evidence of sizes or
timings.

## Still to collect

- TODO: table sizes. Output of `sql/table_sizes.sql` on production.
- TODO: EXPLAIN plans. Both plans from `sql/idx_grade_enrollment.sql` on
  production, with the PostgreSQL version.
- TODO: materialized-view refresh timings for `mv_course_po_coverage` and
  `mv_po_attainment` on production data.
- TODO: backup and restore drill. Dump production, restore into a scratch
  database, run `rebuild_scores --check` (expect 0 mismatches), and record the
  commands and output.
- TODO: Railway backup frequency and retention.
