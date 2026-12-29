-- Negative prices per month: how often, for how many hours, on how many days, and the lowest value.
SELECT
    date_trunc('month', delivery_date)::DATE                                AS month,
    count(*) FILTER (WHERE price_eur_mwh < 0)                               AS negative_intervals,
    round(coalesce(sum(resolution_min) FILTER (WHERE price_eur_mwh < 0), 0) / 60.0, 2) AS negative_hours,
    count(DISTINCT delivery_date) FILTER (WHERE price_eur_mwh < 0)          AS days_with_negative,
    round(min(price_eur_mwh), 2)                                            AS lowest_eur_mwh
FROM prices
GROUP BY ALL
ORDER BY month DESC;
