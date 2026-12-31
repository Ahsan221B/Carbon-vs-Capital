# Databricks notebook source
# MAGIC %md
# MAGIC # Land daily prices
# MAGIC
# MAGIC Data Factory starts this job and tells it where to write. I read the ticker list from the company table in silver, fetch prices one ticker at a time, and write a Parquet file plus a small summary that Data Factory reads for its audit row.

# COMMAND ----------

import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.append(str(Path.cwd().parent / "src"))

from carboncap.config import LANDING, table
from carboncap.prices import YFinanceSource, adjusted_history_changed, fetch_all, start_date

dbutils.widgets.text("landing_folder", "")
dbutils.widgets.text("watermark", "")
dbutils.widgets.text("default_start", "2019-12-31")

# COMMAND ----------

folder = dbutils.widgets.get("landing_folder").removeprefix("files/")
assert folder, "landing_folder is required"
default_start = date.fromisoformat(dbutils.widgets.get("default_start"))
end = date.today() - timedelta(days=1)  # today's session may still be open

# The research table arrives as changes, so silver is the only place that knows the full current list.
# On a brand new lake silver doesn't exist yet, and the first full copy in landing stands in for it.
# A company that was added today gets its prices, with the full history, on the next run.
if spark.catalog.tableExists(table("silver", "company")):
    universe = spark.table(table("silver", "company")).where("is_active")
else:
    universe = spark.read.parquet(f"{LANDING}/research_company_universe_changes").where("is_active AND _cdc_operation = 'snapshot'")
tickers = sorted(r.ticker for r in universe.select("ticker").distinct().collect())
print(f"{len(tickers)} tickers")

# COMMAND ----------

source = YFinanceSource()
start = start_date(dbutils.widgets.get("watermark"), default_start)
prices, failed = fetch_all(source, tickers, start, end)

# A dividend rewrites the whole adjusted history, so those tickers are fetched again from the start
silver = table("silver", "price_daily")
if start > default_start and spark.catalog.tableExists(silver):
    stored = spark.table(silver).where(f"trade_date >= '{start}'").selectExpr("ticker", "cast(trade_date as string) trade_date", "adj_close").toPandas()
    known = {r.ticker for r in spark.table(silver).select("ticker").distinct().collect()}
    again = sorted(set(adjusted_history_changed(prices, stored)) | (set(tickers) - known - set(failed)))
    if again:
        full, failed_again = fetch_all(source, again, default_start, end)
        prices = prices[~prices["ticker"].isin(full["ticker"].unique())]
        import pandas as pd
        prices = pd.concat([prices, full], ignore_index=True)
        failed.update(failed_again)
        print(f"Fetched the full history again for {len(again)} tickers")

# COMMAND ----------

# Fail loudly when the provider is broken instead of landing half a universe
share_failed = len(failed) / max(len(tickers), 1)
print(f"{len(prices)} rows, {len(failed)} tickers failed: {failed}")
assert share_failed <= 0.1, f"{len(failed)} of {len(tickers)} tickers failed, so nothing was landed"

target = Path(LANDING, folder)
target.mkdir(parents=True, exist_ok=True)
prices.to_parquet(target / "prices.parquet", index=False)

summary = Path(LANDING, "_summaries", folder)
summary.mkdir(parents=True, exist_ok=True)
(summary / "summary.json").write_text(json.dumps({
    "rows": len(prices), "watermark": str(prices["trade_date"].max()), "tickers": len(tickers), "failed_tickers": len(failed),
}))
