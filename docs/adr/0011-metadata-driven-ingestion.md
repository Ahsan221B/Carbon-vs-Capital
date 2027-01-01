# ADR 0011: One metadata driven pipeline, with Data Factory writing only to landing

* **Status:** Accepted
* **Date:** 2027-01-01

## Context

There are eight sources of four different kinds: SQL tables, files over HTTP, REST APIs and a Python library. One hand built pipeline per source is quick for the first two and then becomes a maintenance problem, because retries, auditing and error handling get copied and drift apart.

## Decision

**A control table drives everything.** Each row of `etl.source_control` describes one source: its type, address, folder, load type, watermark and a JSON column with the settings that only its type needs. `pl_ingest_master` reads the enabled rows and calls one child pipeline per source type. Adding a source means adding a row.

**Requests come from a query.** For REST sources the control row holds a query against the research database that returns one row per request. The list of companies therefore decides which identifiers are looked up, without any change to a pipeline.

**The watermark moves in the same transaction as the audit row.** `usp_finish_run` writes both or neither, and only on success. A failed run can load something twice, which silver removes, but it can never skip data.

**Data Factory writes only to landing.** It lands raw files under `files/<source>/ingest_date=.../run_id=.../`. Databricks turns them into Delta. The brief asked Data Factory to write bronze directly, but adding metadata columns and handling new columns there would need Mapping Data Flows, which start a Spark cluster of at least 8 vCores.

**Watermarks follow what each source can offer:**

| Source | Watermark |
|---|---|
| Climate TRACE, SEC ticker list | The Last Modified date of the file. The pipeline asks for one byte, reads the header, and skips the download when nothing changed |
| SEC financials, GLEIF, OpenFIGI | Date of the last full copy. These are small, so a full copy is cheaper than working out what changed |
| Prices | Last trading day loaded, with ten days of overlap |
| Research tables | The log sequence number of the last change, since Phase 3 ([ADR 0016](0016-change-data-capture.md)) |

## Alternatives considered

* **One pipeline per source:** easier to read on day one, harder to keep consistent by source eight.
* **Databricks Workflows for everything:** fewer moving parts, but Data Factory is a skill this project is meant to show, and it needs no compute to download a file.
* **Watermark as a date column:** a release date, a trading day and a log sequence number do not share a type. I store text and never compare it with greater than in SQL, because as text 'v5.9' sorts after 'v5.11'.

## Consequences

* A mistake in a control row is a production bug, so CHECK constraints reject bad values when the row is written.
* One failing source does not stop the others, but the run is still marked as failed.
* When someone cancels a run, nothing is left to close its audit row. The next start of the same source marks it as abandoned.
