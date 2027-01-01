# Carbon vs. Capital

**[Explore the results at carbon.iahsanmustafa.com](https://carbon.iahsanmustafa.com)**

[![Map of US plants, coloured by owner](site/og.png)](https://carbon.iahsanmustafa.com)

I am building a batch lakehouse on Azure that links independently measured greenhouse gas emissions to US listed companies, so I can ask whether markets price in carbon. Company climate disclosures are self reported and inconsistent. [Climate TRACE](https://climatetrace.org) publishes satellite and model based emissions for individual facilities, together with who owns them. This project joins that data to SEC financials and daily stock prices, and serves the result to a Power BI dashboard through Snowflake.

**Status:** Phases 0 to 6 are complete. Ten sources arrive in the lake through one metadata driven pipeline, each plant is linked to the listed companies that own it, and a star schema in gold answers the first four research questions with SQL. 35.4% of the emissions in scope belong to a company I can look up on the stock market, or 49.5% without oil and gas production and transport, which have no owner data. Snowflake holds a checked copy of gold with ten reporting views, an interactive website shows the results, and a [Power BI report](powerbi/README.md) with five pages reads the same views.

## Research questions

1. Which listed companies own the most emissions, in absolute terms and per US dollar of revenue?
2. How does carbon intensity vary by sector, and is it improving year over year?
3. What is the carbon footprint of a sample portfolio, weighted by holdings?
4. Do high emission or worsening emission companies show different returns or volatility than their sector peers? (Descriptive only, not causal and not investment advice.)
5. Where do self reported disclosures, if added later, disagree most with Climate TRACE?

## Architecture

I add to this diagram as each piece is built. Every box works today.

```mermaid
flowchart LR
    subgraph Sources
        CT[Climate TRACE files]
        SEC[SEC EDGAR API]
        GL[GLEIF and OpenFIGI]
        PX[Daily prices from yfinance]
    end

    subgraph SQL[Azure SQL free offer]
        RES[(sqldb-research<br/>company universe, holdings,<br/>analyst overrides)]
        CDC[change tables<br/>filled by CDC]
        META[(sqldb-etl-meta<br/>control table, run audit)]
    end

    ADF[Azure Data Factory<br/>metadata driven pipeline]

    subgraph Lake[ADLS Gen2 governed by Unity Catalog]
        LD[landing<br/>raw files]
        BR[bronze<br/>raw Delta, every change]
        SV[silver<br/>current tables]
        MT[silver matching<br/>owner to company,<br/>share of each plant]
        HS[silver history<br/>SCD Type 2]
        GD[gold<br/>star schema]
        MX[gold metrics<br/>intensity, ranks,<br/>portfolios, returns]
    end

    DBX[Azure Databricks<br/>PySpark and Delta]
    KV[Key Vault]
    SF[Snowflake<br/>STAGING, MARTS,<br/>reporting views]
    PBI[Power BI report<br/>five pages]
    WEB[website<br/>on GitHub Pages]

    CT --> ADF
    SEC --> ADF
    GL --> ADF
    RES -- first run, full copy --> ADF
    RES --> CDC
    CDC -- later runs, changes only --> ADF
    META -. config, audit and last LSN .- ADF
    ADF --> LD
    PX --> DBX
    DBX --> LD
    LD --> BR
    BR -- merge with deletes --> SV
    BR -- company versions --> HS
    SV -- ownership change feed --> HS
    SV -- owners, companies,<br/>GLEIF families, overrides --> MT
    MT -. close calls .-> AN[analyst]
    AN -. decisions .-> RES
    MT --> GD
    SV --> GD
    HS --> GD
    DL[list of deals<br/>in the repo] --> GD
    GD --> MX
    GD -. adds up to silver .- SV
    DBX -. transforms .- BR
    KV -. secrets .- ADF
    KV -. secrets .- DBX
    GD --> SF
    MX --> SF --> PBI
    SF -- one checked file --> WEB
    SF -. adds up to gold .- GD

    classDef done fill:#d4edda,stroke:#2e7d32,color:#1b1b1b;

    class RES,CDC,META,LD,BR,SV,HS,MT,AN,DBX,KV,ADF,GD,MX,DL,SF,WEB,PBI done;
```

**What works today**

* **One pipeline for every source.** `pl_ingest_master` reads a control table and calls one of five small pipelines. Adding a source means adding a row, not building a pipeline.
* **Loads that can't skip data.** The watermark moves only after a successful copy, in the same database transaction as the audit row.
* **Bronze keeps the raw truth.** Auto Loader appends new files as text, so a change at the source can't break it.
* **Silver is typed, checked and safe to rerun.** Bad rows go to a quarantine table with the reason. Running the job twice changes nothing the second time.
* **Only changes are read from the database.** Change data capture hands over every insert, update and delete since the last run. If I was away for too long, the pipeline notices and copies the table again ([ADR 0016](docs/adr/0016-change-data-capture.md)).
* **Nothing is forgotten.** Companies and facility owners have a full history with the dates each version was valid, including the ones that were deleted ([ADR 0017](docs/adr/0017-scd2-history.md)).
* **Owners become companies.** 2,754 owner names go through identifiers, GLEIF families, ownership chains and name similarity, in that order. Close calls wait for a person, and a decision by an analyst always wins ([ADR 0018](docs/adr/0018-owner-matching.md)).
* **No ton is counted twice.** The listed company closest to the plant gets its share, and the funds above it get nothing. Shares that the source doesn't know are kept apart from the ones it does ([ADR 0009](docs/adr/0009-attribution-rule.md)).
* **The matching is measured.** 274 labelled owners give 95.3% precision for what the matcher accepts by itself, before any decision by a person. The interval is 89.5% to 98.0%, so the target of 95% is met and not proven ([evaluation](eval/README.md)).
* **Gold adds up.** Emissions that no listed company owns stay visible as their own member, so every total is the same as in silver. 48 checks compare the two after each run ([ADR 0019](docs/adr/0019-gold-star-schema.md)).
* **Revenue meets the right plants.** For the largest deals, emissions before the purchase go to the owner of that time. Without this, Constellation would have seven times its real carbon intensity in 2025 ([ADR 0020](docs/adr/0020-owners-in-the-past.md)).
* **No intensity where it means nothing.** Berkshire, Apple and Procter & Gamble get their emissions and no carbon intensity ([ADR 0021](docs/adr/0021-gold-metrics.md)).
* **Snowflake adds up to gold.** Each load compares row counts, emissions, revenue and prices. A second load skips every table, and a forced one changes 0 of 773,113 rows ([ADR 0022](docs/adr/0022-serving-from-snowflake.md)).
* **The report can't touch the data.** It signs in with its own key, reads views and is refused everywhere else. The trial account ends soon, so I kept [pictures of it](docs/snowflake/README.md).
* **The report is code too.** The model is text, a script writes the pages, and a test checks every field ([ADR 0006](docs/adr/0006-power-bi-pbip-format.md)).
* **Anyone can look at it.** The website is static and costs nothing to run. A test recalculates its portfolios before each publication ([ADR 0023](docs/adr/0023-public-website.md)).
* **No passwords anywhere.** Everything talks through managed identities, and the few secrets live in Key Vault.

**What the data says so far** ([all four answers](docs/research-questions.md))

* Vistra, Duke and Southern own the most emissions. Berkshire Hathaway is fourth.
* The carbon intensity of power companies fell by 24% from 2021 to 2025. Their emissions fell by 4%. Most of the difference is higher revenue.
* In a portfolio of 40 utilities with equal weights, one small company makes up 17% of the carbon intensity.
* I see no clear link between carbon intensity and the return of the next year. This is a description and not a test.

**What I found on the way**

* Two Climate TRACE releases one month apart disagree by 45% on cement and by 46% on oil and gas transport. Any result has to name its release ([ADR 0013](docs/adr/0013-climate-trace-public-package.md)).
* Facility data covers only about two thirds of US cement emissions, but at least 95% in fourteen of the sixteen subsectors.
* Adding up the ownership file makes Vanguard and BlackRock look like the biggest emitters in the country, because it lists shareholders next to operators. My universe has 115 companies that really own plants ([ADR 0012](docs/adr/0012-company-universe-final-rule.md)).
* All five wrong matches in my sample are mistakes in the source and not in the matching. Climate TRACE gives AEP all of a power company that it shares with other utilities.
* Name similarity, the part I expected to matter most, adds two matches. Official lists of subsidiaries do the work.
* Data Factory starts each JSON file with an invisible mark that would have silently removed a full year of SEC data. A test now guards against it.

## Roadmap

| Phase | What I build | Status |
|---|---|---|
| 0. Setup and exploration | Azure resource group, ADLS, Key Vault, Databricks with Unity Catalog, Climate TRACE exploration | Done |
| 1. Ingestion | Azure SQL research and metadata databases, metadata driven ADF pipeline for files, APIs and the database | Done |
| 2. Bronze to silver | Auto Loader, cleaning, units, deduplication, data quality checks and quarantine | Done |
| 3. CDC and SCD2 | Change data capture from Azure SQL, Delta MERGE with deletes, SCD Type 2 history for companies and ownership | Done |
| 4. Entity resolution | Matching Climate TRACE owners to listed companies, with a labelled evaluation set | Done |
| 5. Gold | Star schema, carbon metrics and the first answers | Done |
| 6. Snowflake and Power BI | Marts, roles, reporting views, a website and a dashboard | Done |
| 7. Production polish | CI/CD with GitHub Actions and Databricks Asset Bundles, alerts, documentation | Planned |

## Data sources

| Source | What it gives me | How it arrives |
|---|---|---|
| Climate TRACE v5.10.0 | Facility emissions by month and facility ownership | Public zip package over HTTP |
| SEC EDGAR | Revenue and other financials, CIK to ticker map | REST API |
| GLEIF and OpenFIGI | Legal entity identifiers, subsidiaries of each company, identifier to ticker mapping | REST API |
| yfinance | Daily prices | Python job in Databricks |
| Azure SQL research database | Company universe, sample portfolio, analyst overrides | Change data capture through ADF |

## Repository layout

| Folder | Contents |
|---|---|
| `adf/` | Data Factory pipelines, datasets and linked services (synced from ADF Git mode) |
| `databricks/` | Asset bundle: the Python package, the job notebooks and the job definitions |
| `sql/azure_sql/` | DDL for the Azure SQL databases, numbered in the order they run |
| `notebooks/exploration/` | Phase 0 exploration of Climate TRACE emissions and ownership |
| `docs/adr/` | Architecture decision records |
| `docs/data-dictionary.md` | Every silver and gold table, its key and its known gaps |
| `docs/research-questions.md` | The answers to research questions 1 to 4 |
| `docs/snowflake/` | Snowflake in pictures, because the trial account ends |
| `sql/research_questions/` | The query behind each answer |
| `sql/snowflake/` | Database, roles, reporting views and what I tried out, numbered in the order they run |
| `infra/SETUP_LOG.md` | Every Azure resource I created, with settings, reasons and cost |
| `databricks/seed/` | The deals that moved plants from one owner to another, each with a source |
| `sql/seed/` | The company universe, and the companies I left out with the reason |
| `eval/` | Labelled owners, the predictions for them, and the script that measures precision and recall |
| `site/` | The website, without any framework |
| `site_data/` | The query and the script that build the data file of the website |
| `tests/` | Unit tests that run without Azure |
| `powerbi/` | The Power BI model as text, the script that writes the pages, and a picture of each page |

## Run the tests

The tests need Python 3.11 and Java 17, and no Azure account. Spark downloads the Delta library on the first run. Set `SKIP_DELTA_TESTS=1` to leave out the few tests that need it.

```bash
pip install -r requirements-dev.txt
pytest
```

## Key decisions

Each meaningful choice has an architecture decision record in [`docs/adr/`](docs/adr/). The most useful ones to start with are metadata driven ingestion ([0011](docs/adr/0011-metadata-driven-ingestion.md)), the company universe ([0012](docs/adr/0012-company-universe-final-rule.md)), who gets the emissions of a plant ([0009](docs/adr/0009-attribution-rule.md)), how silver handles bad data and reruns ([0015](docs/adr/0015-silver-quality-and-reruns.md)), how changes become history ([0016](docs/adr/0016-change-data-capture.md) and [0017](docs/adr/0017-scd2-history.md)), what one row means in gold ([0019](docs/adr/0019-gold-star-schema.md)), and how Snowflake serves the report ([0022](docs/adr/0022-serving-from-snowflake.md)).

## Known limitations

* **Ohio Valley Electric.** AEP holds about 43.47% of it, and none of it counts for AEP, because the matching needs a majority.
* **Old owners.** The source can keep the previous owner of a plant for years after a sale. I corrected the cases I found, and there are probably more.
* **Mergers in 2026 and later** need another look with every release, for example Black Hills and NorthWestern, which are now Bright Horizon Energy.
* **Plants in the USA, revenue from the whole world.** Companies with plants abroad look cleaner than they are.

The full lists are in the [evaluation](eval/README.md#known-limitations) and in the [data dictionary](docs/data-dictionary.md#known-gaps).

## Cost

I run this on a personal pay as you go subscription with a $20 monthly budget alert. Storage and Key Vault cost cents, both Azure SQL databases are on the free offer, and Databricks runs on serverless compute only while I use it. The full breakdown will live here when the project is complete.

## Attribution

Emissions data comes from [Climate TRACE](https://climatetrace.org), licensed under CC BY 4.0.
