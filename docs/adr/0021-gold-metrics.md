# ADR 0021: How the metrics are calculated, and for whom they make sense

* **Status:** Accepted
* **Date:** 2027-01-01

## Context

A carbon intensity is one division, and it is easy to get a number that means nothing. Berkshire has 59 Mt of emissions from its power plants and $371 billion of revenue, mostly from insurance and retail. Divided, it looks cleaner than any utility that runs the same kind of plants.

## Decision

**1. Every company has a scope fit.** It follows from what the company does and not from how its number looks, and it is stored in `dim_company` with the reason:

| Scope fit | Meaning | Who |
|---|---|---|
| `core` | The plants in my data are the main source of its direct emissions | Electric utilities and power producers, coal miners, steel makers, independent refiners, cement |
| `partial` | A large part of its own emissions can't be in my data | Companies that produce or move oil and gas, chemicals, miners of other metals, gas utilities, and a few special cases |
| `outside` | Its main business is something else | Everything in the sector `other`, such as Berkshire, Apple and Procter & Gamble |

The rule follows the SIC code, with a short list of exceptions in `scope.py`, each with a reason. For example, Par Pacific is registered as an oil producer and really is a refiner. Chemicals are all `partial`, because the facility data has only about half of the emissions in the subsector other chemicals.

**2. Carbon intensity exists for `core` and `partial`, never for `outside`.** It is tonnes of CO2 equivalent per million US dollars of revenue. `partial` values are usually too low and carry their flag everywhere. A missing value has a reason in `intensity_status`.

**3. Percentile ranks compare `core` companies only,** inside one sector and year, and only when at least five companies have a value. 0 is the lowest intensity in the sector and 1 the highest. Cement has one core company and chemicals have none, so neither sector gets a rank.

**4. Only full calendar years.** A year needs twelve months of emissions in the source. The first half of 2026 is in the facts and in no yearly metric. Change from year to year needs the year right before.

**5. Revenue comes from the current SEC number and, where that has none, from `prior_cik`.** ExxonMobil filed under a new number for 2025 without revenue, and the old number has it. Each year takes all its columns from one of the two and never mixes them. `source_cik` says which.

**6. Portfolio intensity is the weighted average of the intensities of its companies.** Companies without a value are left out and the other weights are scaled up, which is the usual method. `covered_weight_pct` says how much of the portfolio is behind the number. A second version uses `core` companies only. The weights are those of the holdings date for every year, so this is the footprint of today's portfolio and not its history.

**7. Returns and volatility use the adjusted close.**

* The windows are 30, 90 and 365 calendar days.
* The return compares a day with the last trading day at or before the start of the window. If that day is more than a week older than the start, there is no value.
* Volatility is the standard deviation of the daily log returns in the window, times the square root of 252.
* A window needs about 80% of its usual trading days.

**8. Broken prices give no value and never a zero.** The 50 negative prices of Coronado are in quarantine and leave a hole of ten weeks. Its remaining prices jump by a factor of up to 90 in a day, which is a fault in the data. A window that holds a move below one fifth or above five times the day before, or a gap of more than ten days, gets no return and no volatility, and `price_status` says why.

## Alternatives considered

* **Emissions per unit of power or steel:** the better measure inside one industry. It needs production data, and it can't compare sectors.
* **Market value instead of revenue:** common in finance. I have no number of shares in the data yet.
* **Only the revenue of the matching business segment:** it would solve the Berkshire problem. Segment data is not in the SEC frames I load.
* **Dropping Coronado:** it would hide that the source has a problem.

## Consequences

* My emissions are from the USA and revenue is from the whole world. Companies with plants abroad look cleaner than they are. This is the most important warning on any chart of carbon intensity.
* Utilities that buy most of their power, such as Consolidated Edison, have a very low intensity. That is correct for direct emissions and says nothing about the power they deliver.
* Revenue moves with prices. In 2022 oil and power were expensive, so intensity fell without any change at the plants. Always look at the change of emissions next to it.
