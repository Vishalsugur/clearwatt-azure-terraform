-- Freshness: last successful run and newest delivery day loaded. Look into it if hours_since is above 26.
SELECT
    max(CAST(started_at_utc AS TIMESTAMP))                                                         AS last_success_utc,
    round(date_diff('minute', max(CAST(started_at_utc AS TIMESTAMP)), now()::TIMESTAMP) / 60.0, 1) AS hours_since,
    max(CAST(delivery_date AS DATE))                                                               AS newest_delivery_day
FROM runs
WHERE status = 'succeeded';
