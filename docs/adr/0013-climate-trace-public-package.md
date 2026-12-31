# ADR 0013: Ingest the public Climate TRACE package instead of the custom export

* **Status:** Accepted
* **Date:** 2027-01-01

## Context

In Phase 0 I explored release v5.11.0, using an export I had built by hand on the Climate TRACE website. When I started on the pipeline I found that those exports have no fixed address, and that v5.11.0 is not on the public download server. The only full package for the USA at a stable address is under `latest/`, and it contains release v5.10.0.

## Decision

* The pipeline downloads the public USA package. Anyone can run it without an account.
* The original zip stays in landing untouched.
* I unpack only the files I need: emissions and ownership for the 16 subsectors in scope, and country totals for every subsector. The full package is more than 13 GB unpacked, mostly cattle farms.
* The release number is read from the file names and stored on every row.
* The v5.11.0 export stays on my laptop as an independent check.

## What the check showed

The two releases are one month apart. Ten of the sixteen subsectors are the same to within 1%, but some were revised heavily (US totals for 2021 to 2025, in Mt):

| Subsector | v5.10.0 | v5.11.0 | Change |
|---|---|---|---|
| Oil and gas transport | 1,275.7 | 690.3 | down 46% |
| Oil and gas production | 3,342.1 | 2,399.3 | down 28% |
| Cement | 155.2 | 224.9 | up 45% |
| Lime | 185.3 | 140.2 | down 24% |
| Aluminum | 14.7 | 12.7 | down 14% |
| Electricity generation | 8,081.7 | 8,017.5 | down 1% |

## Consequences

* Any result has to name the release it came from, and for cement and oil and gas the release matters a lot. This is a point for the paper, not only for the pipeline.
* When Climate TRACE updates the package, the pipeline picks it up by its Last Modified date.
* Older rows stay in bronze, so two releases can be compared later.
