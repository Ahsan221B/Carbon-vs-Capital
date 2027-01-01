-- Question 1: which listed companies own the most emissions, in total and per dollar of revenue?
-- Emissions belong to the owner of today. The intensity uses the owner of that year (ADR 0020), so
-- it can be lower than emissions divided by revenue. An empty intensity has its reason in the last column.
WITH newest AS (SELECT MAX(year) AS year FROM carbon_capital.gold.metric_company_carbon_annual)
SELECT
    RANK() OVER (ORDER BY m.emissions_tco2e DESC)                        AS place,
    c.ticker, c.company_name, s.sector_name,
    ROUND(m.emissions_tco2e / 1e6, 1)                                    AS emissions_mt,
    ROUND(100 * m.assumed_share, 0)                                      AS assumed_pct,
    ROUND(m.revenue_usd / 1e9, 1)                                        AS revenue_bn_usd,
    ROUND(m.carbon_intensity, 0)                                         AS tonnes_per_million_usd,
    ROUND(m.sector_percentile, 2)                                        AS percentile_in_sector,
    m.scope_fit, m.intensity_status
FROM carbon_capital.gold.metric_company_carbon_annual AS m
JOIN newest ON newest.year = m.year
JOIN carbon_capital.gold.dim_company AS c ON c.company_key = m.company_key
JOIN carbon_capital.gold.dim_sector AS s ON s.sector_key = m.sector_key
WHERE m.emissions_tco2e IS NOT NULL
ORDER BY place
LIMIT 20;
