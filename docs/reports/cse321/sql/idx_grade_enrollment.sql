-- "All grades of one student": query plan with and without an index on
-- grading_grade.enrollment_id (CSE 321 report, Section 4).
-- Run: psql -v ON_ERROR_STOP=1 -f idx_grade_enrollment.sql
--
-- grading_grade has TWO indexes on enrollment_id, and they are duplicates:
--   grade_enrollment_idx                  the named index in Grade.Meta.indexes (spec 5.6)
--   grading_grade_enrollment_id_8fc240c9  the index Django creates for every foreign key
-- If only one is dropped, the planner just uses the other one. So the "without" plan
-- drops both, inside a transaction that is rolled back. The schema is unchanged afterwards.
--
-- The unique index uniq_grade (assessment_id, enrollment_id) starts with assessment_id,
-- so it does not normally serve this query. PostgreSQL 18 can use it with a skip scan,
-- so on 18 the "without" plan is not necessarily a sequential scan.
--
-- DROP INDEX holds an ACCESS EXCLUSIVE lock on grading_grade until the ROLLBACK, so other
-- sessions that read or write grades wait for that time (milliseconds on our data).
-- lock_timeout makes the script give up instead of waiting behind a busy table.
--
-- The student is the seed persona Elif Yildiz. Change the email for another dataset.

-- Both indexes, as evidence of the duplicate.
SELECT indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public' AND tablename = 'grading_grade'
ORDER BY indexname;

\echo '--- Plan with the enrollment_id indexes'
EXPLAIN (ANALYZE, BUFFERS)
SELECT g.*
FROM grading_grade g
JOIN catalog_enrollment e ON e.id = g.enrollment_id
WHERE e.student_id = (
    SELECT id FROM accounts_user WHERE email = 'elif.yildiz@polaris.test'
);

BEGIN;
SET LOCAL lock_timeout = '2s';
DROP INDEX grade_enrollment_idx;
DROP INDEX grading_grade_enrollment_id_8fc240c9;

\echo '--- Plan without any index on enrollment_id'
EXPLAIN (ANALYZE, BUFFERS)
SELECT g.*
FROM grading_grade g
JOIN catalog_enrollment e ON e.id = g.enrollment_id
WHERE e.student_id = (
    SELECT id FROM accounts_user WHERE email = 'elif.yildiz@polaris.test'
);
ROLLBACK;
