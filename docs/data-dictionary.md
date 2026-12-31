# Data dictionary: silver

All tables live in `carbon_capital.silver`. Every table also carries `_batch_id` (the Data Factory run that landed the row), `_source_file`, `_ingested_at`, `_updated_at`, `_row_hash` and `_dq_warnings`. Change Data Feed is on for all of them. Row counts are from 1 January 2027.

| Table | One row is | Key | Rows |
|---|---|---|---|
| `facility` | A Climate TRACE source in scope | `source_id` | 5,355 |
| `emissions_monthly` | One facility in one month, in tonnes of CO2 equivalent over 100 years | `source_id`, `month_start` | 353,430 |
| `facility_ownership` | One ownership path from a top owner down to a facility | `ownership_key` | 13,853 |
| `country_emissions_annual` | US total for one subsector and year, all subsectors | `iso3_country`, `subsector`, `year` | 828 |
| `company` | A company in the universe | `company_id` | 115 |
| `portfolio_holding` | One company in one sample portfolio | `portfolio_code`, `company_id`, `as_of_date` | 127 |
| `sec_ticker` | A ticker registered with SEC | `ticker` | 10,315 |
| `company_fact` | One reported value for a company, year and concept | `cik`, `fiscal_year`, `tag` | 216,975 |
| `company_financials_annual` | One company in one year, one column per measure | `cik`, `fiscal_year` | 42,567 |
| `lei_entity` | A legal entity from GLEIF | `lei` | 101 |
| `security_identifier` | A US share from OpenFIGI | `ticker` | 114 |
| `price_daily` | One share on one trading day | `ticker`, `trade_date` | 198,287 |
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

## Don't add up ownership rows

`facility_ownership` holds several levels of the same chain at once: the company that owns the plant, and the funds that own the company. Adding up the shares counts a plant more than once. The rule for choosing one row per company comes in ADR 0009, in Phase 4.

## Known gaps

* Facilities cover only 57% to 69% of US cement emissions in this release, and about half of other chemicals. The other fourteen subsectors match their country total to within 5%.
* Oil and gas production and transport have no owners at all.
* 14 of the 115 companies have no LEI, and CHS Inc has no FIGI because only its preferred shares are listed.
