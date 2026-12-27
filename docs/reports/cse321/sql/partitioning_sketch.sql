-- NOT applied: discussion only (CSE 321 report, Section 4).
-- Spec 5.6: about 19,000 grades per term and 400,000 over ten years, which indexes handle
-- easily, so we do not partition. This shows what partitioning grading_grade by term would
-- look like. Everything runs inside a transaction that is rolled back.
-- Run: psql -v ON_ERROR_STOP=1 -f partitioning_sketch.sql
--
-- grading_grade has no term column: a grade belongs to an assessment, the assessment to an
-- offering, and the offering to a term. The partitioned copy therefore adds term_id.
--
-- PostgreSQL requires every primary key and unique constraint on a partitioned table to
-- include the partition key. LIKE ... INCLUDING ALL would copy the single-column primary
-- key on id and fail, so the copy takes only defaults and CHECK constraints, and its primary
-- key is (id, term_id). The same rule means uniq_grade (assessment_id, enrollment_id) would
-- have to become (assessment_id, enrollment_id, term_id). That loses nothing here, because
-- an assessment belongs to exactly one term.

BEGIN;

CREATE TABLE grading_grade_p (
    LIKE grading_grade INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    term_id bigint NOT NULL,
    PRIMARY KEY (id, term_id),
    UNIQUE (assessment_id, enrollment_id, term_id)
) PARTITION BY LIST (term_id);

-- One partition per term. 3 is an example term id; grades of every other term go to the
-- default partition.
CREATE TABLE grading_grade_p_term3 PARTITION OF grading_grade_p FOR VALUES IN (3);
CREATE TABLE grading_grade_p_other PARTITION OF grading_grade_p DEFAULT;

-- Fill the copy from the live table, deriving each grade's term.
INSERT INTO grading_grade_p
SELECT g.*, o.term_id
FROM grading_grade g
JOIN outcomes_assessment a ON a.id = g.assessment_id
JOIN catalog_courseoffering o ON o.id = a.offering_id;

-- Partition pruning: a query for one term reads only that term's partition.
EXPLAIN (COSTS OFF)
SELECT count(*) FROM grading_grade_p WHERE term_id = 3;

ROLLBACK;
