# Power BI report

Five pages on top of the ten reporting views in Snowflake. I built everything in the browser, because I have no Windows computer for Power BI Desktop ([ADR 0006](../docs/adr/0006-power-bi-pbip-format.md)).

| Overview | League table |
|---|---|
| ![Overview](screenshots/1_overview.png) | ![League table](screenshots/2_league_table.png) |
| **Carbon and share prices** | **Portfolio** |
| ![Carbon and share prices](screenshots/3_share_prices.png) | ![Portfolio](screenshots/4_portfolio.png) |

The fifth page holds the [sources and limits](screenshots/5_notes.png).

## What is in this folder

| File | Contents |
|---|---|
| `model/01_model.tmdl` | The table of years, 13 relationships and the first measures |
| `model/02_report_helpers.tmdl` | The columns and measures that only the pages need |
| `build_report.py` | Describes the pages and writes a `.pbix` file without any data |
| `screenshots/` | One picture for each page, year 2025 |

## Build it again

1. In the Power BI service, create a semantic model from the ten views in `CARBON_CAPITAL.MARTS`. Use the Snowflake connector with the key of the reporting user.
2. Open the TMDL view of the model, paste `01_model.tmdl`, apply it and refresh. Do the same with `02_report_helpers.tmdl`.
3. Run `python powerbi/build_report.py <semantic model id> <numeric model id> report.pbix` and import the file into the workspace. The first id is in the address of the model.

## How I checked it

* Row counts and tonnes of all ten tables are the same as in Snowflake.
* I compared every year, six companies and all sectors through DAX queries, and then the numbers on the pages with the export of the views.
* A test makes sure that each field on a page exists, and that the warnings stay on the pages.

## Good to know

* The report doesn't refresh by itself after the Snowflake trial. The public results are on the [website](https://carbon.iahsanmustafa.com).
* The map is a scatter chart of longitude and latitude. It needs no map service and no extra permission.
