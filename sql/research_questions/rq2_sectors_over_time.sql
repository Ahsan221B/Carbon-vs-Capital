-- Question 2: how does carbon intensity vary by sector, and is it improving?
-- Only core companies that have a value in every year, so that a new company can't change the trend.
-- The plants are all in the USA, so there is nothing to say about countries yet.
WITH complete AS (
    SELECT company_id FROM carbon_capital.gold.metric_company_carbon_annual
    WHERE scope_fit = 'core' AND carbon_intensity IS NOT NULL
    GROUP BY company_id
    HAVING COUNT(*) = (SELECT COUNT(DISTINCT year) FROM carbon_capital.gold.metric_company_carbon_annual)
)
SELECT
    s.sector_name, m.year, COUNT(*)                                      AS companies,
    ROUND(SUM(m.emissions_tco2e) / 1e6, 1)                               AS emissions_same_plants_mt,
    ROUND(SUM(m.revenue_usd) / 1e9, 1)                                   AS revenue_bn_usd,
    ROUND(SUM(m.emissions_then_tco2e) / (SUM(m.revenue_usd) / 1e6), 0)   AS sector_intensity,
    ROUND(MEDIAN(m.carbon_intensity), 0)                                 AS median_intensity
FROM carbon_capital.gold.metric_company_carbon_annual AS m
JOIN complete ON complete.company_id = m.company_id
JOIN carbon_capital.gold.dim_sector AS s ON s.sector_key = m.sector_key
GROUP BY s.sector_name, s.sort_order, m.year
ORDER BY s.sort_order, m.year;
