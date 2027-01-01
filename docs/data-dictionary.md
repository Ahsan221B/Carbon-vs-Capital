# Data dictionary: silver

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
| `analyst_override` | One decision by an analyst about one owner. It beats every automatic match | `override_id` | 0 |
| `portfolio_holding` | One company in one sample portfolio | `portfolio_code`, `company_id`, `as_of_date` | 127 |
| `sec_ticker` | A ticker registered with SEC | `ticker` | 10,315 |
| `company_fact` | One reported value for a company, year and concept | `cik`, `fiscal_year`, `tag` | 216,975 |
| `company_financials_annual` | One company in one year, one column per measure | `cik`, `fiscal_year` | 42,567 |
| `lei_entity` | A legal entity from GLEIF | `lei` | 101 |
| `lei_child` | A legal entity that one of my companies consolidates, from GLEIF | `lei`, `parent_lei` | 1,681 |
| `security_identifier` | A US share from OpenFIGI | `ticker` | 114 |
| `price_daily` | One share on one trading day | `ticker`, `trade_date` | 198,287 |
| `owner_company_match` | One owner and what the matching decided about it, also when nothing fits | `owner_key` | 2,754 |
| `facility_company_attribution` | The share of one facility that belongs to one listed company | `source_id`, `company_id` | 1,181 |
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
* Ownership has no dates. Emissions of past years are attributed to the owner of today (ADR 0009, rule 7).
* A quarter of the attributed emissions rests on shares that the source doesn't know and I had to fill in.
