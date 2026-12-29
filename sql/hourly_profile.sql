-- Average price by local hour of day, for working days and weekends.
SELECT
    hour(interval_start_local)                                                      AS hour_local,
    round(avg(price_eur_mwh) FILTER (WHERE isodow(interval_start_local) <= 5), 2)   AS weekday_eur_mwh,
    round(avg(price_eur_mwh) FILTER (WHERE isodow(interval_start_local) >= 6), 2)   AS weekend_eur_mwh,
    round(avg(price_eur_mwh), 2)                                                    AS all_days_eur_mwh
FROM prices
GROUP BY ALL
ORDER BY hour_local;
