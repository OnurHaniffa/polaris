-- Rows, columns and size of every table and materialized view in the public schema
-- (CSE 321 report, Section 3). Read-only.
-- Run: psql -v ON_ERROR_STOP=1 -f table_sizes.sql

-- Exact row counts: \gexec runs one count(*) per relation.
SELECT format('SELECT %L AS table_name, count(*) AS rows FROM %I.%I', c.relname, n.nspname, c.relname)
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind IN ('r', 'm')
ORDER BY c.relname \gexec

-- Columns and sizes. Columns are counted from pg_attribute because
-- information_schema.columns does not list materialized views.
SELECT c.relname AS table_name,
       CASE c.relkind WHEN 'm' THEN 'materialized view' ELSE 'table' END AS kind,
       (SELECT count(*) FROM pg_attribute a
        WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped) AS columns,
       pg_size_pretty(pg_relation_size(c.oid))        AS data_size,
       pg_size_pretty(pg_indexes_size(c.oid))         AS index_size,
       pg_size_pretty(pg_total_relation_size(c.oid))  AS total
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind IN ('r', 'm')
ORDER BY pg_total_relation_size(c.oid) DESC, c.relname;
