# ADR 0010: Two free Azure SQL databases, one for research data and one for pipeline metadata

* **Status:** Accepted
* **Date:** 2026-11-06

## Context

The project needs a relational source that analysts edit, so that change data capture has something real to capture. The pipeline also needs somewhere to keep its own state: which sources exist, how far each load got, and what happened in every run. Putting both in one database would be simpler, but in a real company the source system belongs to another team, and an ingestion pipeline should never write into it.

## Decision

* One logical server, `sql-carboncap-dev-zm`, with two databases on the free offer.
* `sqldb-research` is the source system. Data Factory can only read it.
* `sqldb-etl-meta` holds the control table and the run audit. Data Factory can read the `etl` schema and execute its procedures, and has no direct write access.
* Sign in is through Microsoft Entra only. There are no SQL passwords.

## Alternatives considered

* **One database with two schemas:** cheaper to think about, but it blurs who owns what, and the free offer makes the second database free anyway.
* **Pipeline state in Delta tables:** Data Factory would need Databricks compute just to find out what to run.
* **A paid tier:** not needed for a few megabytes.

## Consequences

* The free offer pauses a database when its monthly allowance runs out instead of billing me.
* The auto pause delay is fixed at one hour, so I batch runs together and keep the schedule to once a day.
* The first connection after a pause can fail, so every activity that touches SQL retries.
