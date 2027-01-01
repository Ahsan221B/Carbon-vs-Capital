-- Question 3: what is the carbon footprint of a sample portfolio, weighted by its holdings?
-- One row per portfolio and holding, the largest contributions first. The contributions of all
-- holdings of a portfolio add up to its weighted carbon intensity.
WITH newest AS (SELECT MAX(year) AS year FROM carbon_capital.gold.metric_portfolio_carbon)
SELECT
    p.portfolio_code, p.as_of_date, p.year,
    ROUND(p.weighted_carbon_intensity, 0)                                AS portfolio_intensity,
    ROUND(p.covered_weight_pct, 1)                                       AS covered_pct,
    ROUND(p.weighted_carbon_intensity_core, 0)                           AS core_companies_only,
    c.ticker, ROUND(100 * h.weight, 2)                                   AS weight_pct,
    ROUND(m.carbon_intensity, 0)                                         AS company_intensity,
    ROUND(100 * (h.weight * 100 / p.covered_weight_pct) * m.carbon_intensity / p.weighted_carbon_intensity, 1) AS contribution_pct
FROM carbon_capital.gold.metric_portfolio_carbon AS p
JOIN newest ON newest.year = p.year
JOIN carbon_capital.gold.fact_portfolio_holdings AS h ON h.portfolio_code = p.portfolio_code AND h.date_key = p.date_key
JOIN carbon_capital.gold.metric_company_carbon_annual AS m ON m.company_id = h.company_id AND m.year = p.year
JOIN carbon_capital.gold.dim_company AS c ON c.company_key = h.company_key
WHERE m.carbon_intensity IS NOT NULL
QUALIFY ROW_NUMBER() OVER (PARTITION BY p.portfolio_code ORDER BY h.weight * m.carbon_intensity DESC) <= 8
ORDER BY p.portfolio_code, contribution_pct DESC;
