# Data dictionary

Silver comes first. [Gold](#gold) is at the end.

## Silver

All tables live in `carbon_capital.silver`. Every table also carries `_batch_id` (the Data Factory run that landed the row), `_source_file`, `_ingested_at`, `_updated_at`, `_row_hash` and `_dq_warnings`. Change Data Feed is on for all of them. Row counts are from 1 January 2027.

| Table | One row is | Key | Rows |
|---|---|---|---|
| `facility` | A Climate TRACE source in scope | `source_id` | 5,355 |
| `emissions_monthly` | One facility in one month, in tonnes of CO2 equivalent over 100 years | `source_id`, `month_start` | 353,430 |
| `facility_ownership` | One ownership path from a top owner down to a facility, newest release only | `ownership_key` | 13,853 |
| `country_emissions_annual` | US total for one subsector and year, all subsectors | `iso3_country`, `subsector`, `year` | 828 |
| `company` | A company in the universe | `company_id` | 115 |
| `company_history` | One version of a company. Three closed versions belong to ZZ TEST, the made up company from my CDC test | `version_key` | 118 |
| `facility_ownership_history` | One version of an ownership link | `version_key` | 13,853 |
| `analyst_override` | One decision by an analyst about one owner. It beats every automatic match | `override_id` | 8 |
| `portfolio_holding` | One company in one sample portfolio | `portfolio_code`, `company_id`, `as_of_date` | 127 |
| `sec_ticker` | A ticker registered with SEC | `ticker` | 10,315 |
| `company_fact` | One reported value for a company, year and concept | `cik`, `fiscal_year`, `tag` | 216,975 |
| `company_financials_annual` | One company in one year, one column per measure | `cik`, `fiscal_year` | 42,567 |
| `lei_entity` | A legal entity from GLEIF | `lei` | 101 |
| `lei_child` | A legal entity that one of my companies consolidates, from GLEIF | `lei`, `parent_lei` | 1,681 |
| `security_identifier` | A US share from OpenFIGI | `ticker` | 114 |
| `price_daily` | One share on one trading day | `ticker`, `trade_date` | 198,401 |
| `owner_company_match` | One owner and what the matching decided about it, also when nothing fits | `owner_key` | 2,754 |
| `facility_company_attribution` | The share of one facility that belongs to one listed company | `source_id`, `company_id` | 1,175 |
| `attribution_coverage` | One subsector and year, with the emissions that belong to listed companies | `subsector`, `year` | 96 |
| `change_feed_progress` | How far a change feed has been turned into history | `consumer`, `source_table` | 1 |
| `quarantine` | A row that broke an error rule, as JSON with the reasons | `quarantine_key` | 50 |
| `dq_results` | One quality rule in one run | none, append only | grows |
| `reconciliation_facility_country` | One subsector and year, facilities against the country total | `subsector`, `year` | 80 |

## Columns that need explaining

| Column | Meaning |
|---|---|
| `emissions_monthly.ct_release` | The Climate TRACE release the value came from. Values change between releases, see ADR 0013 |
| `facility_ownership.share_pct` | Share of the facility owned through this path. Null when the source doesn't know it, which is the case for 39% of paths |
| `facility_ownership.chain_links` | Number of steps between the top owner and the facility |
| `facility_ownership.owner_lei` | Only real LEIs. The source also contains words such as "not found", which become null |
| `company.prior_cik` | Earlier SEC number of a company that registered again, such as ExxonMobil |
| `company.match_method` | `lei_isin_figi` when linked by identifiers, `exact_name` when linked by an identical name |
| `company_financials_annual.revenue_tag` | Which of the four revenue concepts was used |
| `company_financials_annual.revenue_change_ratio` | Revenue divided by the revenue of the previous year available |
| `price_daily.adj_close` | Close adjusted for splits and dividends. Use this one for returns |

## History tables

`company_history` and `facility_ownership_history` keep every version I have seen. The current tables hold only the newest one.

| Column | Meaning |
|---|---|
| `valid_from` | When this version started. For companies it is the commit time in Azure SQL. For ownership it is when the release was loaded, because Climate TRACE gives no date |
| `valid_to` | When it ended, not included. The open version has 31 December 9999 |
| `is_current` | True for the open version. A deleted company has no such row |
| `opened_by` | `snapshot` when a full copy brought the version in, otherwise `insert` or `update`. A changed ownership share also counts as an `insert` |
| `closed_by` | What ended the version: `update`, `delete` or `missing_from_full_copy`. For a changed ownership share it says `insert`, because a new path replaced the old one. Null while the version is open |
| `valid_from_lsn` | The log sequence number behind `valid_from`, or the Delta version for ownership |
| `ownership_route` | The ownership path without percentages. Together with `source_id` and `parent_entity_id` it identifies a link |
| `ct_release` | In the ownership history, the release in which this version was first seen |

To see the companies as they were on one day:

```sql
SELECT * FROM carbon_capital.silver.company_history
WHERE valid_from <= '2027-02-01' AND valid_to > '2027-02-01';
```

## Change rows in bronze

`bronze.research_company_universe_changes`, `bronze.research_portfolio_holdings_changes` and `bronze.research_analyst_overrides_changes` hold full copies and changes together. The older tables `bronze.research_company_universe` and `bronze.research_portfolio_holdings` are the full copies from before Phase 3 and no longer grow.

| Column | Meaning |
|---|---|
| `_cdc_operation` | `snapshot`, `insert`, `update` or `delete` |
| `_cdc_lsn` | Log sequence number of the transaction. Every order in silver comes from this |
| `_cdc_seqval` | Order inside one transaction. Empty for a full copy |
| `_cdc_commit_at` | When the transaction was committed |

## Owners and companies

The rules are in [ADR 0009](adr/0009-attribution-rule.md) and [ADR 0018](adr/0018-owner-matching.md), and the quality is measured in [`eval/`](../eval/README.md). The view `owner_match_review` lists the owners that wait for a decision.

**`owner_company_match`**

| Column | Meaning |
|---|---|
| `owner_key` | The entity number from Climate TRACE. Owners in the middle of a path have none, so theirs starts with N and is made from the cleaned name. This is the value for `owner_entity_id` in `research.analyst_overrides` |
| `company_id` | The matched company. For a row that was not accepted it is only the best candidate, so always filter on `status` |
| `method` | The stage that decided: `analyst_override`, `lei`, `permid`, `exact_name`, `gleif_parent_lei`, `gleif_parent_name`, `ownership_chain`, `ownership_chain_unknown_share`, `fuzzy_name`, `no_candidate` or `not_a_company` |
| `score`, `tier`, `status` | `high` is accepted, `medium` is in review, `low` is rejected. An override that rules an owner out is high and rejected |
| `matched_name` | The name or the parent that led to the match |
| `runner_up_company_id`, `runner_up_score` | The second best company, for similar names |
| `automatic_company_id`, `automatic_method`, `automatic_status` | What the automatic stages say without any override |
| `facilities` | Number of plants with this owner anywhere in a path |
| `matcher_version` | Version of the matching code |

**`facility_company_attribution`**

| Column | Meaning |
|---|---|
| `share_reported` | Share from routes where every percentage is known, between 0 and 1 |
| `share_assumed` | Share from routes where I had to fill in an unknown percentage |
| `share_total` | Both together |
| `basis` | `reported`, `assumed` or `mixed` |
| `routes` | Number of different routes from the company to the plant |
| `was_scaled` | True when the source claimed more than 100% for the plant |
| `holder_key` | The owner at the start of the longest route |

`attribution_coverage.has_owner_data` is false for oil and gas production and transport, which have no owners in the source. Filter on `months = 12` for full years.

## Don't add up ownership rows

`facility_ownership` holds several levels of the same chain at once: the company that owns the plant, and the funds that own the company. Adding up the shares counts a plant more than once. Use `facility_company_attribution`, which has one row per plant and company and never goes above 100%.

## Known gaps

* Facilities cover only 57% to 69% of US cement emissions in this release, and about half of other chemicals. The other fourteen subsectors match their country total to within 5%.
* Oil and gas production and transport have no owners at all.
* 14 of the 115 companies have no LEI, and CHS Inc has no FIGI because only its preferred shares are listed.
* Ownership has no dates. Silver attributes the emissions of past years to the owner of today (ADR 0009, rule 7). Gold corrects the largest deals (ADR 0020).
* A quarter of the attributed emissions rests on shares that the source doesn't know and I had to fill in.

## Gold

All tables live in `carbon_capital.gold`. The grain and the keys are in [ADR 0019](adr/0019-gold-star-schema.md), owners of the past in [ADR 0020](adr/0020-owners-in-the-past.md) and the metrics in [ADR 0021](adr/0021-gold-metrics.md). Row counts are from 1 January 2027, after the first eight overrides.

| Table | One row is | Key | Rows |
|---|---|---|---|
| `dim_date` | One day from 2019 to 2030 | `date_key` | 4,383 |
| `dim_sector` | One sector of companies | `sector_key` | 7 |
| `dim_country` | One country | `country_key` | 5 |
| `dim_facility` | One plant, as it is now | `facility_key` | 5,355 |
| `dim_company` | One version of a company, and two fixed members | `company_key` | 117 |
| `ownership_deal` | One plant that changed its owner, with the source | `facility_key`, `company_id` | 69 |
| `fact_emissions_monthly` | One plant, one owner and one month | `facility_key`, `company_id`, `date_key` | 364,980 |
| `fact_company_financials_annual` | One company and one fiscal year | `company_id`, `fiscal_year` | 683 |
| `fact_price_daily` | One company and one trading day | `company_id`, `date_key` | 198,401 |
| `fact_portfolio_holdings` | One company in one portfolio on one day | `portfolio_code`, `company_id`, `date_key` | 127 |
| `metric_company_carbon_annual` | One company and one full year | `company_id`, `year` | 575 |
| `metric_portfolio_carbon` | One portfolio and one full year | `portfolio_code`, `date_key`, `year` | 10 |
| `metric_price_performance` | One company and one trading day | `company_id`, `date_key` | 198,401 |
| `reconciliation` | One check of gold against silver, from the last run | `check_name`, `period` | 48 |
| `change_feed_progress` | How far each fact has read the change feeds | `consumer`, `source_table` | 7 |

**`dim_company`**

| Column | Meaning |
|---|---|
| `company_key` | One version. Facts join on this one |
| `company_id` | The company through all its versions. 0 is `No listed owner` and -1 is `Owner unknown` |
| `is_listed` | False for the two fixed members. Use it to leave them out |
| `valid_from`, `valid_to` | When the version counts. The first version reaches back to 1900 |
| `recorded_from` | When I really recorded the version |
| `scope_fit`, `scope_reason` | `core`, `partial` or `outside`, and why. Carbon intensity exists for the first two |

**`fact_emissions_monthly`**

| Column | Meaning |
|---|---|
| `company_id`, `company_key` | The owner of today |
| `owner_then_company_id`, `owner_then_company_key` | The owner in that month, corrected for the deals in `ownership_deal` |
| `is_before_deal`, `deal_id` | Marks the rows where the two differ |
| `emissions_reported_tco2e`, `emissions_assumed_tco2e` | The part of a listed company, by kind of share |
| `emissions_unattributed_tco2e` | The part that no listed company owns |
| `emissions_tco2e` | The sum of the three. Adding it up over everything gives the total of silver |

**`fact_company_financials_annual`**

| Column | Meaning |
|---|---|
| `source_cik`, `is_from_prior_cik` | The SEC number that the year comes from |

**`metric_company_carbon_annual`**

| Column | Meaning |
|---|---|
| `emissions_tco2e`, `emissions_change` | Emissions of today's plants, and the change against the year before for the same plants |
| `emissions_then_tco2e` | Emissions of the plants it owned in that year |
| `carbon_intensity` | `emissions_then_tco2e` per million dollars of revenue |
| `carbon_intensity_reported` | The same with reported shares only |
| `intensity_status` | `ok`, or the reason for an empty value: `outside_scope`, `no_plants` or `no_revenue` |
| `sector_percentile`, `sector_peers` | Place among the core companies of its sector, from 0 (lowest intensity) to 1, and how many there are |

**`metric_portfolio_carbon`**

| Column | Meaning |
|---|---|
| `weighted_carbon_intensity`, `covered_weight_pct` | The weighted average, and the share of the portfolio behind it |
| `weighted_carbon_intensity_core`, `core_weight_pct` | The same with core companies only |

**`metric_price_performance`**

| Column | Meaning |
|---|---|
| `return_30d`, `return_90d`, `return_365d` | Change of the adjusted close over so many calendar days. 0.1 means 10% |
| `volatility_30d` and so on | Yearly volatility from the daily returns in the window |
| `price_status_30d` and so on | `ok`, `too_short` or `broken_prices` |

To get the emissions of companies and everybody else for one year:

```sql
SELECT c.is_listed, ROUND(SUM(f.emissions_tco2e) / 1e6, 1) AS mt
FROM carbon_capital.gold.fact_emissions_monthly AS f
JOIN carbon_capital.gold.dim_company AS c ON c.company_key = f.company_key
JOIN carbon_capital.gold.dim_date AS d ON d.date_key = f.date_key
WHERE d.year = 2025
GROUP BY c.is_listed;
```

## Snowflake

Snowflake holds a copy of gold in `CARBON_CAPITAL.MARTS`, with the same names, keys and values. `reconciliation` and `change_feed_progress` stay behind, and so does the column `_updated_at`. The report reads only the views below ([ADR 0022](adr/0022-serving-from-snowflake.md)).

| View | One row is | Used for |
|---|---|---|
| `V_COMPANY` | A company in its newest version, and the two fixed members | Names, sectors and scope fit on every page |
| `V_MONTH` | A month with emissions | Charts over time |
| `V_DATA_STATUS` | One row in total | Release, newest month, newest price and time of the last load |
| `V_EMISSIONS_MONTHLY` | A month, subsector, country and owner, with both owner roles | Overview |
| `V_FACILITY_YEAR` | A plant and year, with its place and largest owner. 2026 has six months, see `MONTHS` | Map |
| `V_COMPANY_LEAGUE` | A company and full year | League table. `INTENSITY_NOTE` is the warning that belongs to the intensity |
| `V_CARBON_VS_MARKET` | A company and year, with the return and volatility of the year after | Carbon and market |
| `V_PORTFOLIO_HOLDING` | A holding of a portfolio in one year. `CONTRIBUTION` adds up to the intensity of the portfolio | Portfolio |
| `V_PORTFOLIO_SECTOR` | A sector of a portfolio in one year | Portfolio |
| `V_PORTFOLIO_COMPARISON` | A year, with the utilities portfolio next to the synthetic benchmark. `DIFFERENCE` 0.1 means 10% | Portfolio |

`STAGING.LOAD_PROGRESS` holds the version of each gold table that was loaded last.
