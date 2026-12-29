-- Cheapest 3-hour block per delivery day, for example to plan flexible load such as battery charging.
WITH hourly AS (
    SELECT
        delivery_date,
        date_trunc('hour', interval_start_utc)  AS hour_utc,
        min(interval_start_local)               AS hour_local,
        avg(price_eur_mwh)                      AS price
    FROM prices
    GROUP BY ALL
),
windows AS (
    SELECT
        delivery_date,
        hour_local          AS window_start_local,
        avg(price) OVER w   AS avg_price,
        count(*) OVER w     AS hours
    FROM hourly
    WINDOW w AS (PARTITION BY delivery_date ORDER BY hour_utc ROWS BETWEEN CURRENT ROW AND 2 FOLLOWING)
)
SELECT
    delivery_date,
    window_start_local,
    round(avg_price, 2) AS avg_eur_mwh
FROM windows
WHERE hours = 3
QUALIFY row_number() OVER (PARTITION BY delivery_date ORDER BY avg_price) = 1
ORDER BY delivery_date DESC;
