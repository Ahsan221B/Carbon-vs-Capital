# ADR 0012: The company universe is every 10-K filer that owns a facility in scope

* **Status:** Accepted (completes ADR 0005)
* **Date:** 2027-01-01

## Context

ADR 0005 set a rule and a target of 200 to 250 companies, and left the list for later. The ownership data now shows who is really there. I also plan a research paper, where a larger sample is better than a round number.

## Decision

A company is in the universe when all of these are true:

1. It appears as an owner of at least one Climate TRACE facility in scope.
2. It can be linked to an SEC registration, in one of two ways:
   * **By identifier (92 companies):** the owner's LEI gives its ISINs through GLEIF, the ISIN gives a ticker through OpenFIGI, and the ticker gives the SEC number.
   * **By exact name (23 companies):** only when the identifiers lead nowhere, and only when the cleaned names are identical. Nothing fuzzy.
3. It has filed a 10-K since June 2025.
4. It is not a bank, broker, asset manager or fund, judged by SIC code.
5. It is not a majority owned subsidiary of another company on the list, judged by the ownership chain.

The result is **115 companies**. The 63 that were linked but left out are listed with the reason in `sql/seed/company_universe_excluded.csv`.

## Why it is 115 and not 200

Most US power plants belong to cooperatives, cities, private equity and private companies, which have no shares to analyse. Oil and gas production has no ownership data at all. 115 is what the evidence supports, and padding the list would add companies without emissions.

## Alternatives considered

* **Keep asset managers:** by a naive sum, Vanguard and BlackRock would each be linked to more emissions than any company that runs a power plant.
* **Only US incorporated companies:** this would drop LyondellBasell and Smurfit Westrock, which are run like US companies and file 10-Ks.
* **Fuzzy name matching now:** that belongs in Phase 4, with a labelled test set to measure it.

## Consequences

* Sectors come from SIC codes. Three companies are set by hand because their code is misleading: Cheniere, ONEOK and Energy Fuels.
* 28 companies outside the five sectors, such as Procter & Gamble and Alphabet, are kept as `other` because they own plants in scope.
* ExxonMobil moved to a new SEC registration in 2026, so the table has a `prior_cik` column to keep its history.
* The LEI column in the source contains words such as "not found". Only 81.6% of owner rows for companies have a real LEI, not the 97% I reported in notebook 02, which counted those words as values.
