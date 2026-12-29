-- One line per delivery day: base price (average of all intervals), low, high, spread and negative prices.
SELECT
    delivery_date,
    bidding_zone,
    count(*)                                           AS intervals,
    round(avg(price_eur_mwh), 2)                       AS base_eur_mwh,
    round(min(price_eur_mwh), 2)                       AS min_eur_mwh,
    round(max(price_eur_mwh), 2)                       AS max_eur_mwh,
    round(max(price_eur_mwh) - min(price_eur_mwh), 2)  AS spread_eur_mwh,
    count(*) FILTER (WHERE price_eur_mwh < 0)          AS negative_intervals,
    string_agg(DISTINCT source, ',')                   AS source
FROM prices
GROUP BY ALL
ORDER BY delivery_date DESC;
