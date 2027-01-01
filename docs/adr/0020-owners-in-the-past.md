# ADR 0020: Move the emissions of the largest deals to the owner of that time

* **Status:** Accepted (limits rule 7 of ADR 0009)
* **Date:** 2027-01-01

## Context

Climate TRACE gives one owner per plant and no dates. ADR 0009 therefore counts a plant for its owner of today in every year. For a table of today's owners that is fine. For carbon intensity it is not.

Constellation shows why. It bought Calpine in January 2026 and reports the revenue of Calpine only from then on. Dividing the emissions of both companies in 2025 by the revenue of one of them gives 1,975 tonnes per million dollars. With the plants it really owned in 2025, the answer is 279.

## Decision

**I keep both answers in the same row.** `fact_emissions_monthly` has two roles for the company:

* `company_id`: the owner of today, as in silver.
* `owner_then_company_id`: the owner in that month, as far as I know it.

They are the same for almost every row. They differ only for plants in a short list of deals that I looked up, each with a source. The list is a file in the repo, `databricks/seed/ownership_deals.csv`, and the job loads it into `gold.ownership_deal`.

**The seller gets the emissions when it is in my universe.** Otherwise they go to `No listed owner`. Both roles add up to the same total.

**A month belongs to the buyer when it closed the deal by the 15th.** Monthly data can't do better than that.

**Which role a metric uses:**

| Metric | Role | Why |
|---|---|---|
| Carbon intensity | Owner at the time | Revenue and emissions must describe the same company |
| Change of emissions from year to year | Owner of today | The same plants in both years. Otherwise buying a plant looks like polluting more |

## The deals

| Buyer | Plants | Seller | Closed |
|---|---|---|---|
| Constellation | The Calpine fleet | Energy Capital Partners | 7 January 2026 |
| Core Natural Resources | Seven mines of Arch Resources | Arch, merged into it | 14 January 2025 |
| Hallador | Merom | Hoosier Energy | 21 October 2022 |
| CMS Energy | New Covert | Eastern Generation | 31 May 2023 |
| AEP | Oregon Clean Energy Center | Private owners | March 2026 |
| Par Pacific | Billings refinery and its share of Yellowstone Energy | ExxonMobil | 1 June 2023 |
| Berkshire Hathaway | Plants of Occidental Chemical | Occidental | 2 January 2026 |
| Vistra | Four plants of Lotus Infrastructure | Lotus | 22 October 2025 |

I found them by going through the largest plants of the companies with the most emissions and asking for each whether the owner was the same in 2021. For AEP I know the month from the announcement and not the exact day.

## Alternatives considered

* **Only a flag:** honest, but every user of the data would have to solve the problem again.
* **Changing silver:** silver shows what the source says. My research belongs one layer higher.
* **A full ownership history from filings or from older releases of the data:** the right answer for the paper, and weeks of work. Older releases are not at a stable address.

## Consequences

* The list covers purchases that the source already knows. It can't bring back plants that a company of my universe sold to somebody else. NRG and PSEG sold large fleets in 2021 and 2022, and their emissions before the sale are too low here.
* Smaller deals are missing. I looked at the large plants only.
* The list needs a look with every new release.
