# ADR 0019: The gold star schema, its grain and its keys

* **Status:** Accepted
* **Date:** 2027-01-01

## Context

Gold answers the research questions and is what Snowflake and Power BI will read. A star schema goes wrong quietly when nobody has written down what one row means, so I fixed the grain and the key of every table before I wrote any code.

Three things need care here:

* Most emissions in scope belong to nobody on the stock market. If I leave them out, gold no longer adds up to silver, and every total looks smaller than it is.
* The company history starts on 1 January 2027, but the facts go back to 2019.
* Silver has to be able to change without gold being rebuilt from nothing, and a rerun must not change a single row.

## Decision

**Facts**

| Table | One row is | Key |
|---|---|---|
| `fact_emissions_monthly` | One plant, one owner and one month | `facility_key`, `company_id`, `date_key` |
| `fact_company_financials_annual` | One company and one fiscal year | `company_id`, `fiscal_year` |
| `fact_price_daily` | One company and one trading day | `company_id`, `date_key` |
| `fact_portfolio_holdings` | One company in one portfolio on one day | `portfolio_code`, `company_id`, `date_key` |

**Dimensions**

| Table | One row is | Key |
|---|---|---|
| `dim_company` | One version of a company (SCD Type 2), plus two fixed members | `company_key` |
| `dim_facility` | One plant, as it is now | `facility_key`, the source number |
| `dim_sector` | One sector of companies | `sector_key` |
| `dim_country` | One country | `country_key`, ISO 3166 with three letters |
| `dim_date` | One day from 2019 to 2030 | `date_key`, for example 20251231 |

**1. Every plant and month adds up to silver.** What listed companies don't own goes to one of two fixed members of `dim_company`:

* `No listed owner` (company 0): the source knows the owners, and this part is not owned by a company of my universe.
* `Owner unknown` (company -1): the source names no owner at all. All of oil and gas production and transport is here.

So a plant that Duke owns to 80% has two rows per month. The sum over all rows is the total of silver, and a question about companies filters on `is_listed`.

**2. Reported and assumed shares stay apart.** The measures are `emissions_reported_tco2e`, `emissions_assumed_tco2e` and `emissions_unattributed_tco2e`, and `emissions_tco2e` is their sum. They are decimals with six digits and not floating point numbers. Decimals give the same sum in any order, so a rerun gives the same bytes.

**3. Facts carry two company columns.** `company_key` points to the version that was valid. `company_id` stays the same through all versions, so one company can be followed through a change of its name without a join.

**4. A fact belongs to the version that was valid at the end of its period.** That is the end of the month for emissions, 31 December for financials, and the day itself for prices and holdings. If a company is edited three times in one day, the last version gets the facts of that day.

**5. The first version of each company reaches back to 1900.** I don't know what the company looked like before my history started, and the oldest version I have is the best answer. The real start is kept in `recorded_from`, so nobody mistakes the extension for a fact.

**6. The key of a company version is a short text and not a number.** It is the first 16 characters of the hash that silver already uses. A number from a counter would change when a table is rebuilt. A 64 bit number would be rounded in Power BI, which is exact only up to 15 digits.

**7. The sector of a company and the subsector of a plant are two different things.** Berkshire is `other`, and its power plants are `electricity-generation`. `dim_sector` describes companies, and the subsector is a column of `dim_facility`.

**8. The made up company from my CDC test stays out of gold.** Its history is useful in silver and would only confuse a dashboard.

**9. Gold reads only what changed where that saves work.**

| Table | What happens in a run |
|---|---|
| `fact_emissions_monthly` | The change feeds of emissions and attribution name the plants that changed, and only those are calculated again. A change in the companies or in the deals of ADR 0020 touches every plant, so then all are |
| `fact_price_daily` and the returns | The change feed of prices names the tickers that changed. A new price moves every window that ends after it, so the whole ticker is calculated again |
| Everything else | Calculated in full and merged on a row hash. These tables have at most a few hundred rows |

If a change feed is no longer there, gold calculates the table in full. That is safe, because unlike the history tables in silver it can always be rebuilt.

**10. The job checks itself.** `gold.reconciliation` compares gold with silver for emissions, attributed emissions, revenue and prices, and the job fails when a check does.

## Alternatives considered

* **Leaving out emissions without a listed owner:** a smaller table, and a wrong total on the first page of the dashboard.
* **One row per plant and month, with the company in a bridge table:** the textbook answer for several owners. It makes every query harder, and it is easy to forget the weights.
* **A surrogate key for plants:** useful when plants have versions. They have none here.
* **Starting every first version on its real date:** correct, and then no fact before 2027 finds a company.
* **Only views and no tables:** nothing to keep in step, but Snowflake needs tables to load from.

## Consequences

* Counting rows in `fact_emissions_monthly` doesn't count plants. Use a distinct count of `facility_key`.
* All plants are in the USA, because that is the package I load. `dim_country` is ready for more, and until then the country question can't be answered.
* The checks run after the tables are written. A failed check stops the job and shows up red, but the tables already hold the new rows.
