-- Question 4: do companies with high or rising emissions show other returns or volatility than their peers?
-- Emissions of one year are compared with the 365 days to the end of the NEXT year, when they could
-- have been known. Every company is measured against the median of its own sector, in percentage points.
-- Groups are made inside a sector. This describes the past. It explains nothing and predicts nothing.
WITH year_end AS (
    SELECT p.company_id, YEAR(p.trade_date) AS year, p.return_365d, p.volatility_365d
    FROM carbon_capital.gold.metric_price_performance AS p
    QUALIFY ROW_NUMBER() OVER (PARTITION BY p.company_id, YEAR(p.trade_date) ORDER BY p.trade_date DESC) = 1
),
joined AS (
    SELECT m.year, m.sector_key, m.company_id, m.sector_percentile, m.emissions_change, y.return_365d, y.volatility_365d
    FROM carbon_capital.gold.metric_company_carbon_annual AS m
    JOIN year_end AS y ON y.company_id = m.company_id AND y.year = m.year + 1
    WHERE m.sector_percentile IS NOT NULL AND m.emissions_tco2e >= 100000 AND y.return_365d IS NOT NULL
),
relative AS (
    SELECT j.*,
        100 * (return_365d - MEDIAN(return_365d) OVER (PARTITION BY year, sector_key))         AS excess_return,
        100 * (volatility_365d - MEDIAN(volatility_365d) OVER (PARTITION BY year, sector_key)) AS excess_volatility
    FROM joined AS j
),
grouped AS (
    SELECT 'carbon intensity' AS grouped_by, year, excess_return, excess_volatility,
        CASE WHEN sector_percentile < 1 / 3.0 THEN '1 low' WHEN sector_percentile <= 2 / 3.0 THEN '2 middle' ELSE '3 high' END AS company_group
    FROM relative
    UNION ALL
    SELECT 'change of emissions', year, excess_return, excess_volatility,
        CASE WHEN emissions_change < -0.05 THEN '1 falling' WHEN emissions_change <= 0.05 THEN '2 stable' ELSE '3 rising' END
    FROM relative WHERE emissions_change IS NOT NULL
)
SELECT
    grouped_by, company_group, CAST(year AS STRING) AS emissions_year, COUNT(*) AS companies,
    ROUND(MEDIAN(excess_return), 1)                                      AS return_vs_sector_pp,
    ROUND(MEDIAN(excess_volatility), 1)                                  AS volatility_vs_sector_pp
FROM grouped GROUP BY grouped_by, company_group, year
UNION ALL
SELECT grouped_by, company_group, 'all years', COUNT(*), ROUND(MEDIAN(excess_return), 1), ROUND(MEDIAN(excess_volatility), 1)
FROM grouped GROUP BY grouped_by, company_group
ORDER BY grouped_by, company_group, emissions_year;
