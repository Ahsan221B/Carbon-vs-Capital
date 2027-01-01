# ADR 0023: A static website next to the Power BI report

* **Status:** Accepted
* **Date:** 2027-01-01

## Context

I want people to open the results for years without an account, and I want to pay nothing for it. The Snowflake trial ends after 30 days. A Power BI report with a free license is hard to share, and a visitor needs to understand it quickly.

## Decision

**1. The main link is a static website.** It lives in `site/`, has no server and no database, and GitHub Pages publishes it at [carbon.iahsanmustafa.com](https://carbon.iahsanmustafa.com). The Power BI report stays as the business intelligence part of the project.

**2. The page reads one file.** `site/data.json` comes from the reporting views in Snowflake. `site_data/` has the query and the script that build it. The same export gives the same file, byte by byte.

**3. The file is checked before it goes online.** A test adds up the months, recalculates both portfolios from the companies and compares them with the official numbers. The publishing workflow runs it again and stops when it fails.

**4. No daily prices.** The page shows only my own yearly returns and volatility, because the prices themselves are for personal use.

**5. Every limit stays visible.** Assumed shares are striped, partial companies are marked, and an intensity never appears without the note on plants in the USA and revenue from the whole world.

## Alternatives considered

* **Only Power BI:** good for the skill, and the free license limits how I can share it.
* **A server with a database:** every visitor would cost compute, and it has to be maintained. The data changes once a month at most.
* **My own web server:** the site would go offline when I change or cancel the server.

## Consequences

* The page is a snapshot. It shows its release and its load date at the bottom.
* A new release needs a new data file, and a pull request shows me what changed before it is public. Starting this from the pipeline is part of Phase 7.
* When the Snowflake trial is over, the export has to read the same numbers from gold.
