# Databricks notebook source
# MAGIC %md
# MAGIC # Silver to gold
# MAGIC
# MAGIC I build the star schema and the metrics on top of it. The grain and the keys are in ADR 0019, owners of the past in ADR 0020 and the metrics in ADR 0021. The two large facts read the change feeds of silver and calculate only what changed. The rest is small, so it is calculated in full and merged on a hash. At the end the job compares gold with silver and fails when they disagree.

# COMMAND ----------

import csv
import sys
from pathlib import Path

from pyspark.sql import functions as F

sys.path.append(str(Path.cwd().parent / "src"))

from carboncap import gold as g
from carboncap import metrics as m
from carboncap.config import table
from carboncap.delta import upsert
from carboncap.incremental import Feed, combine, only, replace_part

dbutils.widgets.text("run_label", "manual")
run_label = dbutils.widgets.get("run_label")
PROGRESS = table("gold", "change_feed_progress")


def silver(name):
    return spark.table(table("silver", name))


def gold(name):
    return spark.table(table("gold", name))


def publish(df, name, keys):
    upsert(spark, df, table("gold", name), keys, delete_missing=True)

# COMMAND ----------

# Dimensions first, because every fact looks for its company version
publish(g.dim_date(spark), "dim_date", ["date_key"])
publish(g.dim_sector(spark), "dim_sector", ["sector_key"])
publish(g.dim_country(spark), "dim_country", ["country_key"])
publish(g.dim_facility(silver("facility"), silver("facility_ownership")), "dim_facility", ["facility_key"])
publish(g.dim_company(silver("company_history")), "dim_company", ["company_key"])
companies = gold("dim_company")

# The deals are a file in the repo, so every change has a commit and a source
with open(Path.cwd().parent / "seed" / "ownership_deals.csv", encoding="utf-8", newline="") as file:
    deals = [{k: v or None for k, v in row.items()} for row in csv.DictReader(file)]
deals = spark.createDataFrame([tuple(d.values()) for d in deals], ", ".join(f"{c} string" for c in deals[0]))
publish(g.ownership_deal(deals, silver("facility_company_attribution"), silver("facility_ownership"), silver("company")), "ownership_deal", ["facility_key", "company_id"])

# COMMAND ----------

# Emissions. A changed plant is calculated again, and a changed company or deal touches everything
emissions_feed = Feed(spark, PROGRESS, [table("gold", "fact_emissions_monthly")])
plants = combine(
    emissions_feed.changed(table("silver", "emissions_monthly"), "source_id"),
    emissions_feed.changed(table("silver", "facility_company_attribution"), "source_id"),
    emissions_feed.changed(table("silver", "facility_ownership"), "source_id"),
)
# Ask for both before deciding, because every feed has to be noted as read
company_changes = emissions_feed.changed(table("gold", "dim_company"), "company_key")
deal_changes = emissions_feed.changed(table("gold", "ownership_deal"), "facility_key")
if company_changes != set() or deal_changes != set():
    plants = None
if plants != set():
    fact = g.fact_emissions_monthly(only(silver("emissions_monthly"), "source_id", plants), silver("facility_company_attribution"), silver("facility_ownership"), companies, gold("ownership_deal"))
    replace_part(spark, fact, table("gold", "fact_emissions_monthly"), ["facility_key", "company_id", "date_key"], "facility_key", plants)
print(f"fact_emissions_monthly: {'all plants' if plants is None else f'{len(plants)} plants'} calculated")

# COMMAND ----------

# Prices and returns. One new day moves every window that ends after it, so a ticker is always calculated in full
price_feed = Feed(spark, PROGRESS, [table("gold", "fact_price_daily"), table("gold", "metric_price_performance")])
tickers = price_feed.changed(table("silver", "price_daily"), "ticker")
if price_feed.changed(table("gold", "dim_company"), "company_key") != set():
    tickers = None
ids = None
if tickers is not None:
    ids = {r["company_id"] for r in only(companies.where("is_listed"), "ticker", tickers).select("company_id").distinct().collect()}
if ids != set():
    # A company can have prices under an old ticker too, and they belong to the same series
    names = None if ids is None else {r["ticker"] for r in only(companies.where("is_listed"), "company_id", ids).select("ticker").distinct().collect()}
    replace_part(spark, g.fact_price_daily(only(silver("price_daily"), "ticker", names), companies), table("gold", "fact_price_daily"), ["company_id", "date_key"], "company_id", ids)
    replace_part(spark, m.price_performance(only(gold("fact_price_daily"), "company_id", ids)), table("gold", "metric_price_performance"), ["company_id", "date_key"], "company_id", ids)
print(f"fact_price_daily: {'all companies' if ids is None else f'{len(ids)} companies'} calculated")

# COMMAND ----------

publish(g.fact_company_financials_annual(silver("company_financials_annual"), companies), "fact_company_financials_annual", ["company_id", "fiscal_year"])
publish(g.fact_portfolio_holdings(silver("portfolio_holding"), companies), "fact_portfolio_holdings", ["portfolio_code", "company_id", "date_key"])
publish(m.company_carbon_annual(gold("fact_emissions_monthly"), gold("fact_company_financials_annual"), companies), "metric_company_carbon_annual", ["company_id", "year"])
publish(m.portfolio_carbon(gold("fact_portfolio_holdings"), gold("metric_company_carbon_annual")), "metric_portfolio_carbon", ["portfolio_code", "date_key", "year"])

# COMMAND ----------

# Keys: none empty, none twice, and every one leads to its dimension
company, day = {"company_key": (companies, "company_key")}, {"date_key": (gold("dim_date"), "date_key")}
plant = {"facility_key": (gold("dim_facility"), "facility_key")}
tables = {
    "dim_date": (["date_key"], {}), "dim_sector": (["sector_key"], {}), "dim_country": (["country_key"], {}),
    "dim_facility": (["facility_key"], {"country_key": (gold("dim_country"), "country_key")}),
    "dim_company": (["company_key"], {"sector_key": (gold("dim_sector"), "sector_key")}),
    "ownership_deal": (["facility_key", "company_id"], plant),
    "fact_emissions_monthly": (["facility_key", "company_id", "date_key"], {**company, **day, **plant, "owner_then_company_key": (companies, "company_key")}),
    "fact_price_daily": (["company_id", "date_key"], {**company, **day}),
    "fact_company_financials_annual": (["company_id", "fiscal_year"], {**company, **day}),
    "fact_portfolio_holdings": (["portfolio_code", "company_id", "date_key"], {**company, **day}),
    "metric_company_carbon_annual": (["company_id", "year"], company),
    "metric_portfolio_carbon": (["portfolio_code", "date_key", "year"], day),
    "metric_price_performance": (["company_id", "date_key"], day),
}
problems = {name: found for name, (keys, parents) in tables.items() if (found := g.broken_keys(gold(name), keys, parents))}
without_country = companies.where("is_listed AND country_key IS NULL").count()
if without_country:
    problems["dim_company"] = [f"{without_country} versions with a country that dim_country doesn't know"]
missing_deals = {r["deal_id"] for r in deals.select("deal_id").collect()} - {r["deal_id"] for r in gold("ownership_deal").select("deal_id").distinct().collect()}
if missing_deals:
    # Not an error: a decision by an analyst can take a plant away from the buyer
    print(f"These deals touch no plant at the moment: {sorted(missing_deals)}")
assert not problems, f"Broken keys in gold: {problems}"

checks = g.reconcile(spark, silver, gold)
(checks.withColumn("run_label", F.lit(run_label)).withColumn("checked_at", F.current_timestamp())
 .write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(table("gold", "reconciliation")))
failed = gold("reconciliation").where("NOT passed")
if failed.count():
    display(failed)
    raise AssertionError("Gold does not add up to silver. See gold.reconciliation")

# Only now the change feeds count as read. After a failure the next run does the work again
emissions_feed.done()
price_feed.done()

# COMMAND ----------

for name in tables:
    print(f"{name}: {gold(name).count()} rows")
display(gold("reconciliation"))
