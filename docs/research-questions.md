# The research questions, answered with SQL

Each question is one query in [`sql/research_questions/`](../sql/research_questions/). The numbers are from 1 January 2027, with Climate TRACE v5.10.0 and the eight overrides of [ADR 0018](adr/0018-owner-matching.md). Everything here describes data. Nothing is a cause, a forecast or investment advice. All four queries give the same rows in Databricks and in Snowflake.

**Read this first**

* My emissions are from plants in the USA, and revenue is from the whole world.
* Oil and gas production and transport have no owners in the source, so they belong to no company here.
* Some shares of plants are assumed. The column `assumed_pct` says how much.

## 1. Which listed companies own the most emissions?

[`rq1_largest_emitters.sql`](../sql/research_questions/rq1_largest_emitters.sql), year 2025, the first ten of twenty rows:

| Place | Company | Emissions (Mt) | Assumed | Tonnes per million USD | Percentile in sector |
|---|---|---|---|---|---|
| 1 | Vistra | 92.3 | 20% | 5,000 | 0.94 |
| 2 | Duke Energy | 85.2 | 0% | 2,685 | 0.72 |
| 3 | Southern Co | 76.8 | 0% | 2,598 | 0.69 |
| 4 | Berkshire Hathaway | 58.6 | 1% | none | none |
| 5 | Constellation Energy | 50.4 | 89% | 279 | 0.14 |
| 6 | American Electric Power | 49.5 | 0% | 2,163 | 0.61 |
| 7 | NextEra Energy | 43.2 | 1% | 1,673 | 0.42 |
| 8 | Entergy | 37.7 | 0% | 2,912 | 0.81 |
| 9 | NRG Energy | 35.4 | 1% | 1,153 | 0.28 |
| 10 | Marathon Petroleum | 35.3 | 94% | 266 | 0.33 |

Power companies lead the list. Size and intensity are different things: Constellation is fifth by emissions of its plants of today, and its intensity is one of the lower ones. Most of those plants came with Calpine in January 2026, so they don't count for its intensity of 2025. Berkshire gets no intensity, because most of its revenue has nothing to do with its power plants.

## 2. How does carbon intensity vary by sector, and is it improving?

[`rq2_sectors_over_time.sql`](../sql/research_questions/rq2_sectors_over_time.sql), core companies with a value in all five years:

| Sector | Companies | Emissions of the same plants, 2021 and 2025 (Mt) | Change | Tonnes per million USD, 2021 and 2025 | Change |
|---|---|---|---|---|---|
| Power and utilities | 36 | 798.1 and 764.2 | 4% lower | 2,152 and 1,635 | 24% lower |
| Oil and gas (refiners) | 7 | 92.5 and 93.5 | 1% higher | 238 and 216 | 9% lower |
| Metals and mining | 11 | 118.6 and 109.6 | 8% lower | 1,111 and 1,186 | 7% higher |

Power has the highest intensity of the three. Its intensity fell by a quarter, but its emissions fell by only 4%, and they have risen again since 2023. Most of the improvement comes from revenue, which grew by 26%. Metals show the opposite: the same plants emit less, and the intensity is higher. Revenue was almost the same in both years. The difference is Core Natural Resources, which merged with Arch in January 2025. The mines of Arch count for it from then on and not before, because Arch is not in my universe. So look at the change of the same plants to see what happens at the plants, and at the intensity to see what a company owns for its revenue.

All plants are in the USA, so the part of the question about countries stays open. Chemicals have no core company and cement has one.

## 3. What is the carbon footprint of a sample portfolio?

[`rq3_portfolio_footprint.sql`](../sql/research_questions/rq3_portfolio_footprint.sql), holdings of 31 December 2026 with emissions and revenue of 2025:

| Portfolio | Tonnes per million USD | Weight covered | Core companies only | Largest contributions |
|---|---|---|---|---|
| Sample carbon sectors, 87 companies | 1,543 | 97.7% | 2,066 | Hallador 11.1%, NACCO 7.0%, Alliance Resource 6.3% |
| Sample utilities, 40 companies | 2,156 | 97.5% | 2,271 | Hallador 17.3%, Talen 7.6%, Vistra 5.9% |

A few small companies shape the result. Hallador has a weight of 2.5% in the utilities and makes up 17% of their intensity, because it has one large coal plant and little revenue. Both portfolios are made up and equally weighted, so this shows the method and says nothing about a real fund.

In Snowflake the larger portfolio is the benchmark of the smaller one. The utilities are 39.8% above it. All 40 utilities are also among the 87 companies, and that makes the difference look smaller than it is. The benchmark is a simulated portfolio of 87 companies across carbon-intensive sectors. It does not represent a real market index or the broader investment market.

## 4. Do high or rising emissions come with other returns or volatility?

[`rq4_returns_and_volatility.sql`](../sql/research_questions/rq4_returns_and_volatility.sql). Emissions of one year are compared with the share price of the next year. Every company is measured against the median of its sector, in percentage points. These are medians over all years together, 2021 to 2025 for intensity and 2022 to 2025 for the change:

| Group inside the sector | Cases | Return against the sector | Volatility against the sector | Return in single years, lowest and highest |
|---|---|---|---|---|
| Low intensity | 75 | +0.3 | -0.8 | -4.2 and +4.1 |
| Middle | 88 | -1.4 | +0.4 | -5.6 and +1.0 |
| High intensity | 89 | +2.1 | 0.0 | +0.2 and +4.5 |
| Emissions falling by more than 5% | 57 | +1.4 | -0.2 | -5.6 and +3.5 |
| Stable | 95 | +0.3 | 0.0 | -3.0 and +2.0 |
| Emissions rising by more than 5% | 50 | -1.8 | +0.5 | -11.2 and +2.8 |

I see no clear pattern. Companies with a high intensity did a little better than their sector, by about two points at the median, and the sign was the same in all five years. Companies with rising emissions did a little worse, but the sign changed in the last year. The differences are small next to the usual ups and downs of a share, a group has only 9 to 27 companies in a year, and the years are not independent.

What this can't show: company size, debt, fuel prices and regulation all differ between the groups, and I don't control for any of them. I also didn't test whether the differences are larger than chance. That is work for the paper.
