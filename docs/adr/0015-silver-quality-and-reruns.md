# ADR 0015: Quarantine bad rows, and merge on a row hash so that reruns change nothing

* **Status:** Accepted
* **Date:** 2027-01-01

## Context

Silver has to handle bad rows without hiding them, and it has to give the same result however often it runs. Gold will later read only what changed, through Change Data Feed, so a rerun that rewrites identical rows would look like new data.

## Decision

* **Rules are data.** Each table has a short list of named rules with a severity. A row that breaks an error rule goes to `silver.quarantine` as JSON, with the names of the rules it broke. A row that breaks a warning rule stays, and carries the warning with it.
* **Unknown counts as a failure.** If a rule can't be evaluated because a value is missing, the row does not pass.
* **Every run is counted.** `silver.dq_results` gets one row per rule per run, which will feed the data quality page of the dashboard.
* **Merge on a hash.** Each row carries a hash of its business columns, and the merge updates a row only when the hash differs.
* **Bronze stays untyped.** CSV columns are text and JSON responses are stored whole, so a change at the source can't break bronze.
* **Transformations are plain functions.** They take and return DataFrames, so the tests run on a laptop without Azure.

## Alternatives considered

* **Dropping bad rows:** simple, and nobody would ever know.
* **Delta Live Tables expectations:** less code, but it ties the logic to one product and is harder to test locally.
* **Overwriting silver on every run:** also repeatable, but it would mark every row as changed in the change feed.

## Consequences

* I ran the job twice on the same data. The second run inserted, updated and deleted zero rows in all twelve tables.
* On the first load, 50 prices went to quarantine. They belong to one stock that left the main exchange, whose adjusted close turned negative after dividend adjustments.
