-- Why rows were rejected, per delivery day.
SELECT
    delivery_date,
    reject_reason,
    count(*) AS rows
FROM rejected
GROUP BY ALL
ORDER BY delivery_date DESC, rows DESC;
