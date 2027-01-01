# ADR 0016: Change data capture for the research tables

* **Status:** Accepted
* **Date:** 2027-01-01

## Context

Analysts edit three tables in `sqldb-research`. Until now I copied them in full on every run, which hides two things: what happened between two runs, and what was deleted. I needed a way to read only the changes.

The database is on the Azure SQL free offer, which gives 100,000 vCore seconds a month and only stays free because the database pauses itself. So before switching anything on I checked whether change data capture (CDC) would keep it awake.

## What I found out first

* Microsoft states that the CDC scan has no effect on auto pause, and that capture simply stops while a serverless database is paused ([documentation](https://learn.microsoft.com/en-us/azure/azure-sql/database/change-data-capture-overview?view=azuresql-db)).
* The free offer runs on vCores, and CDC works on every vCore tier.
* Changes are thrown away after 3 days unless I ask for longer. My triggers are often stopped for weeks.

I also measured it, on 1 January 2027:

| What I measured | Result |
|---|---|
| Time from the last query to the automatic pause, with CDC on | 16 minutes |
| Allowance used in the same 97 minutes awake, with CDC (`sqldb-research`) | 3,499 vCore seconds |
| The same for a database without CDC (`sqldb-etl-meta`) | 3,434 vCore seconds |

So CDC makes no visible difference. A normal refresh keeps the database awake for about 25 minutes, which is around 900 vCore seconds. Even one refresh every day stays far below the free 100,000.

## Decision

**CDC, not change tracking.** It keeps every step with its time and its values, which is what a history needs.

**The position is a log sequence number (LSN).** It lives in the watermark column of the control table. `usp_finish_run` moves it in the same transaction as the audit row, and only after the files are safely in landing. If a run fails, the next one reads the same range again and silver removes the overlap.

**Data Factory decides what to do on every run:**

| Situation | What happens |
|---|---|
| No stored LSN | Full copy |
| Stored LSN is still inside the retention | Only the changes after it |
| Stored LSN is older than the retention | Full copy, and silver works out what changed and what was deleted |
| Nothing changed | No copy at all, but the LSN still moves, so a quiet table never falls behind the retention |

**Retention is 30 days.** The tables are tiny, so this costs nothing.

**Full copies and changes share one shape and one folder.** Every row says which operation it was, its LSN and its commit time. Bronze keeps all of them and silver needs only one piece of code.

**Order comes from the LSN, never from the arrival of a file.** Late files, repeated files and reruns therefore all give the same result.

## Alternatives considered

* **Change tracking:** lighter, and my fallback if CDC had kept the database awake. It only says that a row changed, not how often or what it looked like in between.
* **A date column:** `updated_at` can't show deletes, and it is only right if every edit remembers to set it.
* **Keep the full copies and compare them:** fine for 115 rows, but it misses anything that happened between two copies.
* **The CDC connector of Data Factory:** it runs on its own cluster that is billed by the hour.

## Consequences

* A full copy is labelled with the LSN from just before it was read. If someone edits a row in those few seconds, the current state is still right after the next run, but the history can show that edit slightly too early.
* If a table is emptied completely while the LSN is out of date, the full copy has no rows and the deletes are not noticed.
* A new column in a source table isn't captured until I create a second capture instance.
* Capture can't be paused or slowed down in Azure SQL. It runs every 20 seconds while the database is awake.
* The list of companies in the price job now comes from silver, so a company added today gets its prices on the next run.
