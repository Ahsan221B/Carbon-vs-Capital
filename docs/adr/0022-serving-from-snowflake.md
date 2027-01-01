# ADR 0022: How Snowflake serves the report

* **Status:** Accepted
* **Date:** 2027-01-01

## Context

Snowflake gives Power BI its own compute, so that a dashboard never wakes up Databricks. It runs on a trial for 30 days, on my own budget, and a report breaks easily when it depends on the layout of tables.

## Decision

**1. The report reads views and never a table.** Each view lists its columns. A new column in a table doesn't reach the report by accident, and I can rebuild a table as long as the view stays the same. The warning that belongs to a carbon intensity is a column of the view, so no chart can lose it.

**2. Two roles, and a user without a password for each.** `CARBON_LOADER` creates and fills tables. `CARBON_REPORTER` reads the views in `MARTS`, and for it a table doesn't even seem to exist. Both users sign in with a key, and the private keys are in Key Vault. The views belong to `SYSADMIN`, so neither the loader nor the report can change them.

**3. A load is one transaction per table.** Staging is filled and counted first. Then a DELETE, a MERGE and the note about the loaded version happen together. A table whose version in Delta hasn't changed is skipped.

**4. Loading is a job of its own and not a part of the daily refresh.** When the trial is over, the lake goes on working and only the copy gets old.

**5. The cost has a hard limit.** One extra small warehouse goes to sleep after 60 seconds, and a resource monitor stops everything at 20 credits. Three full loads, all views and my experiments took 0.27 credits.

**6. Seven days of Time Travel for `MARTS`.** The standard is one day, which is too short for a mistake on a Friday. The tables have about 60 MB, so the extra days cost almost nothing.

## Alternatives considered

* **Letting Power BI read the tables:** less to write, and every change of a table could break a page.
* **One user for loading and reporting:** a stolen report login could then delete the data.
* **Dynamic tables or streams and tasks in Snowflake:** good tools when the data changes in Snowflake itself. My data changes in the lake.
* **Clustering keys:** my largest table has four partitions, so there is nothing to skip.
* **An adaptive warehouse:** it is billed by query, and my account even created one when I didn't name the type. A fixed size is easier to predict on a small budget.

## Consequences

* A view breaks when a column it needs is renamed or removed. The load creates tables only when they are missing, so a change of columns needs a manual step.
* The copy is as fresh as the last load. `V_DATA_STATUS` shows when that was.
* The benchmark in `V_PORTFOLIO_COMPARISON` is my larger sample portfolio. It contains the smaller one, which makes the difference look smaller than it is.
