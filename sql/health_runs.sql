-- Health dashboard: one line per day with run counts, duration and data quality.
SELECT
    CAST(started_at_utc AS DATE)                                    AS run_date,
    count(*)                                                        AS runs,
    count(*) FILTER (WHERE status = 'succeeded')                    AS succeeded,
    count(*) FILTER (WHERE status <> 'succeeded')                   AS failed,
    round(avg(duration_s), 2)                                       AS avg_duration_s,
    sum(rows_valid)                                                 AS rows_valid,
    sum(rows_rejected)                                              AS rows_rejected,
    round(100.0 * sum(rows_rejected) / nullif(sum(rows_in), 0), 1)  AS reject_pct,
    round(100.0 * avg(completeness), 1)                             AS avg_completeness_pct
FROM runs
GROUP BY ALL
ORDER BY run_date DESC;
