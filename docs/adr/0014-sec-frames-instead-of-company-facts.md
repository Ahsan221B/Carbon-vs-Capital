# ADR 0014: Load SEC financials by concept and year instead of company by company

* **Status:** Accepted
* **Date:** 2027-01-01

## Context

The brief planned one call to the SEC company facts API per company. Data Factory bills every copy for at least one minute, so 115 companies would mean 115 copies on every refresh, and most of each file would be facts I don't use.

## Decision

I use the SEC frames API, which returns one concept for one year for every company that reported it. Nine concepts over six years come down to nine copy activities, because Data Factory can walk through the years inside one activity.

## Alternatives considered

* **Company facts per company:** more detail, about thirteen times the copies, and the list of calls grows with the universe.
* **The bulk company facts file:** a single download, but well over a gigabyte for a few columns.

## Consequences

* I get financials for more than 6,000 companies, not only mine, which gives the paper a comparison group for no extra cost.
* A frame holds the latest filed value for a period, so restated figures replace the original ones. That is right for this analysis, but it can't show what investors knew at the time.
* Companies tag revenue in different ways. Silver takes the first of four tags with a positive value and records which one it used.
* Fiscal years that don't match the calendar are assigned by SEC to the closest calendar year.
