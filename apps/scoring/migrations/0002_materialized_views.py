from django.db import migrations

COVERAGE_SQL = """
CREATE MATERIALIZED VIEW mv_course_po_coverage AS
SELECT lo.offering_id,
       w.program_outcome_id,
       SUM(w.weight)                        AS total_weight,
       COUNT(DISTINCT w.learning_outcome_id) AS lo_count
FROM outcomes_lopoweight w
JOIN outcomes_learningoutcome lo ON lo.id = w.learning_outcome_id
GROUP BY lo.offering_id, w.program_outcome_id
WITH DATA;

CREATE UNIQUE INDEX mv_course_po_coverage_key
    ON mv_course_po_coverage (offering_id, program_outcome_id);
"""

ATTAINMENT_SQL = """
CREATE MATERIALIZED VIEW mv_po_attainment AS
SELECT p.id                     AS program_id,
       m.cohort_year,
       s.term_id,
       s.program_outcome_id,
       COUNT(*) FILTER (WHERE s.score IS NOT NULL)                       AS students_scored,
       COUNT(*) FILTER (WHERE s.score >= p.attainment_threshold)         AS students_attaining,
       AVG(s.score)                                                      AS mean_score
FROM scoring_studentposcore s
JOIN catalog_programoutcome     po ON po.id = s.program_outcome_id
JOIN catalog_programoutcomeset  ps ON ps.id = po.po_set_id
JOIN catalog_program            p  ON p.id  = ps.program_id
JOIN accounts_programmembership m  ON m.user_id = s.student_id
                                  AND m.program_id = p.id
                                  AND m.role = 'student'
WHERE s.scope = 'term'
GROUP BY p.id, m.cohort_year, s.term_id, s.program_outcome_id
WITH DATA;

CREATE UNIQUE INDEX mv_po_attainment_key
    ON mv_po_attainment (program_id, cohort_year, term_id, program_outcome_id);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("scoring", "0001_initial"),
        ("outcomes", "0001_initial"),
        ("catalog", "0001_initial"),
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(COVERAGE_SQL, reverse_sql="DROP MATERIALIZED VIEW mv_course_po_coverage;"),
        migrations.RunSQL(ATTAINMENT_SQL, reverse_sql="DROP MATERIALIZED VIEW mv_po_attainment;"),
    ]
