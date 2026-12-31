# Databricks notebook source
# MAGIC %md
# MAGIC # Bronze to silver
# MAGIC
# MAGIC For each table I read bronze, apply the typed transformation, check the quality rules, send bad rows to a quarantine table, and merge the good rows into silver. The number of failures per rule goes to `silver.dq_results`.

# COMMAND ----------

import sys
from pathlib import Path

from pyspark.sql import functions as F

sys.path.append(str(Path.cwd().parent / "src"))

from carboncap import cdc
from carboncap import silver as s
from carboncap.config import table
from carboncap.delta import apply_changes, current_version, upsert
from carboncap.quality import check, split, summarise
from delta.tables import DeltaTable

dbutils.widgets.text("run_label", "manual")
run_label = dbutils.widgets.get("run_label")


def bronze(name):
    return spark.table(table("bronze", name))


def has(name):
    return spark.catalog.tableExists(table("bronze", name))


def record(summary):
    (summary.withColumn("run_label", F.lit(run_label)).withColumn("checked_at", F.current_timestamp())
     .write.mode("append").option("mergeSchema", "true").saveAsTable(table("silver", "dq_results")))


def quarantine(bad, name):
    """Keep each bad row once, with the rules it failed and its content as JSON."""
    content = [c for c in bad.columns if not c.startswith("_")]
    rows = bad.select(
        F.lit(name).alias("table_name"), F.col("_dq_errors").alias("failed_rules"),
        F.to_json(F.struct(*content)).alias("row_json"), "_batch_id",
        F.lit(run_label).alias("run_label"), F.current_timestamp().alias("quarantined_at"),
    ).withColumn("quarantine_key", F.sha2(F.concat_ws("|", "table_name", "row_json"), 256)).dropDuplicates(["quarantine_key"])
    target = table("silver", "quarantine")
    if not spark.catalog.tableExists(target):
        rows.limit(0).write.saveAsTable(target)
    (DeltaTable.forName(spark, target).alias("t").merge(rows.alias("s"), "t.quarantine_key = s.quarantine_key")
     .whenNotMatchedInsertAll().execute())


def publish(df, name, keys, rules, delete_missing=False):
    checked = check(df, rules)
    record(summarise(checked, rules, name))
    good, bad = split(checked)
    quarantine(bad, name)
    upsert(spark, good, table("silver", name), keys, delete_missing)
    print(f"{name}: {spark.table(table('silver', name)).count()} rows")


def silver(name):
    return spark.table(table("silver", name))


def publish_changes(typed, name, keys, rules, history=None, tracked=None):
    """Apply the change log of a research table: the current state, and the history when I ask for one."""
    log = cdc.change_log(typed, keys)
    checked = check(log.where("NOT _deleted"), rules)
    good, bad = split(checked)
    quarantine(bad.drop("_deleted"), name)
    # A bad edit is set aside and the last good version stays. Deletes always count.
    log = good.unionByName(log.where("_deleted"), allowMissingColumns=True)
    newest = cdc.current_state(log, keys)
    record(summarise(check(newest.where("NOT _deleted").drop("_dq_warnings"), rules), rules, name))
    apply_changes(spark, newest, table("silver", name), keys)
    print(f"{name}: {silver(name).count()} rows")
    if history:
        versions = cdc.scd2(log, keys, tracked)
        upsert(spark, versions, table("silver", history), ["version_key"], delete_missing=True)
        print(f"{history}: {silver(history).count()} versions")


def progress(source):
    """The last version of a table whose change feed I have already turned into history."""
    target = table("silver", "change_feed_progress")
    spark.sql(f"CREATE TABLE IF NOT EXISTS {target} (consumer string, source_table string, version bigint, updated_at timestamp)")
    row = spark.table(target).where(f"consumer = 'silver_history' AND source_table = '{source}'").first()
    return row["version"] if row else None


def save_progress(source, version):
    spark.sql(f"""
        MERGE INTO {table("silver", "change_feed_progress")} AS t
        USING (SELECT 'silver_history' AS consumer, '{source}' AS source_table, {version} AS version) AS s
        ON t.consumer = s.consumer AND t.source_table = s.source_table
        WHEN MATCHED THEN UPDATE SET version = s.version, updated_at = current_timestamp()
        WHEN NOT MATCHED THEN INSERT (consumer, source_table, version, updated_at) VALUES (s.consumer, s.source_table, s.version, current_timestamp())
    """)


def publish_history_from_feed(name, history, keys, tracked, prepare):
    """Build SCD2 from the Delta change feed, reading only the versions I have not seen yet."""
    source, target = table("silver", name), table("silver", history)
    last, newest = progress(name), current_version(spark, source)
    if last is None or not spark.catalog.tableExists(target):
        log = cdc.log_from_table(prepare(spark.read.option("versionAsOf", newest).table(source)), newest)
        upsert(spark, cdc.scd2(log, keys, tracked), target, ["version_key"], delete_missing=True)
    elif newest > last:
        feed = (spark.read.option("readChangeFeed", "true").option("startingVersion", last + 1)
                .option("endingVersion", newest).table(source))
        log = cdc.log_from_change_feed(prepare(feed), silver(history), keys)
        upsert(spark, cdc.scd2(log, keys, tracked), target, ["version_key"])
    # The history is written first. If the job stops in between, the same versions are read again, which changes nothing.
    save_progress(name, newest)
    print(f"{history}: {silver(history).count()} versions, change feed read up to version {newest}")

# COMMAND ----------

# Climate TRACE. Facilities come first because ownership is checked against them.
if has("climate_trace_emissions"):
    publish(s.facility(bronze("climate_trace_emissions")), "facility", ["source_id"], s.facility_rules())
    publish(s.emissions_monthly(bronze("climate_trace_emissions")), "emissions_monthly", ["source_id", "month_start"], s.emissions_rules())
    ownership = s.facility_ownership(bronze("climate_trace_ownership"), silver("facility"))
    # A link that is missing from the newest package has ended, so it leaves the current table. If half
    # the links are gone, the package is more likely broken than the owners are, and I stop.
    before = silver("facility_ownership").count() if spark.catalog.tableExists(table("silver", "facility_ownership")) else 0
    arrived = ownership.count()
    assert arrived >= 0.5 * before, f"The newest ownership package has {arrived} links and silver has {before}, so I did not load it"
    publish(ownership, "facility_ownership", ["ownership_key"], s.ownership_rules(), delete_missing=True)
    publish_history_from_feed("facility_ownership", "facility_ownership_history", s.OWNERSHIP_KEYS, s.OWNERSHIP_TRACKED, s.ownership_link)
    publish(s.country_emissions_annual(bronze("climate_trace_country_emissions")), "country_emissions_annual", ["iso3_country", "subsector", "year"], s.country_rules())

# COMMAND ----------

# Research database, from change data capture. Deleted rows leave the current table and stay in the history.
if has("research_company_universe_changes"):
    publish_changes(s.company(bronze("research_company_universe_changes")), "company", s.COMPANY_KEYS, s.company_rules(), "company_history", s.COMPANY_TRACKED)
if has("research_portfolio_holdings_changes"):
    publish_changes(s.portfolio_holding(bronze("research_portfolio_holdings_changes")), "portfolio_holding", s.HOLDING_KEYS, s.holding_rules())
if has("research_analyst_overrides_changes"):
    publish_changes(s.analyst_override(bronze("research_analyst_overrides_changes")), "analyst_override", s.OVERRIDE_KEYS, s.override_rules())

# COMMAND ----------

# SEC, identifiers and prices. A response I can't parse must stop the job, not turn into missing rows.
for name, schema in [("sec_company_tickers", s.TICKERS), ("sec_frames", s.FRAME), ("gleif_lei_records", s.LEI_DOC)]:
    if has(name):
        broken = s.unparsed_lines(bronze(name), schema)
        assert broken == 0, f"{broken} responses in bronze.{name} have no data block"

if has("sec_company_tickers"):
    publish(s.sec_ticker(bronze("sec_company_tickers")), "sec_ticker", ["ticker"], s.ticker_rules())
if has("sec_frames"):
    publish(s.company_fact(bronze("sec_frames")), "company_fact", ["cik", "fiscal_year", "tag"], s.fact_rules())
    publish(s.company_financials_annual(silver("company_fact")), "company_financials_annual", ["cik", "fiscal_year"], s.financials_rules())
if has("gleif_lei_records"):
    publish(s.lei_entity(bronze("gleif_lei_records")), "lei_entity", ["lei"], s.lei_rules())
if has("openfigi_mapping"):
    publish(s.security_identifier(bronze("openfigi_mapping")), "security_identifier", ["ticker"], s.identifier_rules())
if has("price_daily"):
    publish(s.price_daily(bronze("price_daily")), "price_daily", ["ticker", "trade_date"], s.price_rules())

# COMMAND ----------

# Table level checks that compare one source with another
checks = []
if has("climate_trace_emissions"):
    recon = s.facility_vs_country(silver("emissions_monthly"), silver("country_emissions_annual"))
    recon.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(table("silver", "reconciliation_facility_country"))
    checks.append(("reconciliation_facility_country", "facilities_match_country_total", recon.count(), recon.where("NOT within_tolerance").count()))
if has("research_company_universe_changes") and has("sec_company_tickers"):
    companies = silver("company")
    checks.append(("company", "cik_and_ticker_known_to_sec", companies.count(), companies.join(silver("sec_ticker"), ["cik", "ticker"], "left_anti").count()))
if has("research_company_universe_changes") and has("gleif_lei_records"):
    companies = silver("company").where("lei IS NOT NULL")
    checks.append(("company", "lei_known_to_gleif", companies.count(), companies.join(silver("lei_entity"), "lei", "left_anti").count()))
if has("research_company_universe_changes") and has("sec_frames"):
    companies = silver("company")
    known = silver("company_financials_annual").where("revenue_usd IS NOT NULL").select("cik").distinct()
    either = companies.join(known, companies.cik == known.cik, "left_anti").join(known, companies.prior_cik == known.cik, "left_anti")
    checks.append(("company", "has_revenue", companies.count(), either.count()))
if has("research_company_universe_changes") and has("price_daily"):
    companies = silver("company").where("is_active")
    checks.append(("company", "has_prices", companies.count(), companies.join(silver("price_daily"), "ticker", "left_anti").count()))
if checks:
    record(spark.createDataFrame([(t, n, "warn", r, f) for t, r, n, f in checks], "table_name string, rows_checked long, severity string, rule_name string, rows_failed long")
           .select("table_name", "rows_checked", "rule_name", "severity", "rows_failed"))

# COMMAND ----------

display(spark.table(table("silver", "dq_results")).where(F.col("run_label") == run_label).orderBy("table_name", "rule_name"))
