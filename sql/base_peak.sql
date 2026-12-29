-- Monthly base, peak and off-peak prices.
-- Peak = Monday to Friday, 08:00 to 20:00 local time (the usual peak-load definition).
WITH p AS (
    SELECT
        *,
        isodow(interval_start_local) <= 5
            AND hour(interval_start_local) >= 8
            AND hour(interval_start_local) < 20 AS is_peak
    FROM prices
)
SELECT
    date_trunc('month', delivery_date)::DATE                                     AS month,
    bidding_zone,
    count(DISTINCT delivery_date)                                                AS days,
    round(avg(price_eur_mwh), 2)                                                 AS base_eur_mwh,
    round(avg(price_eur_mwh) FILTER (WHERE is_peak), 2)                          AS peak_eur_mwh,
    round(avg(price_eur_mwh) FILTER (WHERE NOT is_peak), 2)                      AS offpeak_eur_mwh,
    round(avg(price_eur_mwh) FILTER (WHERE is_peak) - avg(price_eur_mwh), 2)     AS peak_premium_eur_mwh
FROM p
GROUP BY ALL
ORDER BY month DESC;
