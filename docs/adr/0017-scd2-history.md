# ADR 0017: SCD Type 2 history for companies and ownership

* **Status:** Accepted
* **Date:** 2027-01-01

## Context

A company can change its ticker, its sector or its SEC number, and a power plant can change its owner. If silver only keeps the latest value, last year's emissions end up with this year's owner. The brief asks for history on both (FR-11).

## Decision

Each history table has one row per version, with `valid_from`, `valid_to` and `is_current`. The current tables stay as they are, so nothing that reads them has to change.

* **A version runs from `valid_from` up to but not including `valid_to`.** The open version ends on 31 December 9999, so a join on a date needs no special case for null.
* **A new version needs a real change.** I compare a hash of the tracked columns. An edit that only touches `updated_at`, or a new Climate TRACE release with the same owner, opens nothing.
* **A delete closes the last version.** The row leaves the current table and `closed_by` says why.
* **One transaction gives at most one version,** because nobody could ever see the steps inside it. Bronze still has them.

**The two histories are built in different ways, on purpose:**

| | `company_history` | `facility_ownership_history` |
|---|---|---|
| Source | The change rows in bronze | Delta Change Data Feed of `silver.facility_ownership` |
| Why | The change feed of the current table only shows the difference between two runs, so three edits in one batch would become one | The source is a complete package each time, so the difference between two runs is all there is |
| `valid_from` means | When the change was committed in Azure SQL | When the release was loaded. Climate TRACE doesn't say when an owner changed |
| Rebuild | Computed from all of bronze on every run, then merged by hash. That is cheap for a few hundred rows and makes late changes trivial | Only keys that appear in the feed. The last version I read is in `silver.change_feed_progress` |

**What identifies an ownership link.** The path in the source contains percentages, such as `Con Ed [51.0%]`. If I used it as the key, every changed share would look like one owner leaving and another arriving. The history uses the path without the percentages.

## A bug this uncovered

`facility_ownership` kept links from every package it had ever seen, so an owner that sold a plant would have stayed forever. Only the newest package counts now. If a package has fewer than half of the links in silver, the job stops, because a broken download is more likely than a mass sale.

## Alternatives considered

* **`APPLY CHANGES` in Delta Live Tables:** a few lines instead of a module, but it needs its own pipeline type and can't be tested on a laptop.
* **History only in gold:** fewer tables in silver, but then gold can't be rebuilt from silver without losing the past.
* **Starting every first version in 1900:** it makes joins to old emissions easy, but it claims something I don't know. Gold can extend the first version backwards when it needs to.

## Consequences

* The history starts on the day I switched it on. Anything older is not in there.
* Portfolio holdings get no history table. Each one already has an `as_of_date`, and every edit stays in bronze.
* Closed ownership versions exist nowhere else, because the current table only knows the present. The job therefore never rebuilds that table. If the stored progress gets lost, it starts again from the newest version the history mentions, and reading a version twice changes nothing.
* If the ownership history falls so far behind that the change feed has been cleaned up, the job fails and does not guess.
