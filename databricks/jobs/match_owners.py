# Databricks notebook source
# MAGIC %md
# MAGIC # Match owners to listed companies
# MAGIC
# MAGIC I read the owners, the companies, their subsidiaries and the decisions of the analysts from silver. Every owner gets one row in `silver.owner_company_match`, also when nothing fits. From the accepted ones I work out which company gets which share of each facility. The rules are in ADR 0009 and ADR 0018.

# COMMAND ----------

import sys
from pathlib import Path

from pyspark.sql import functions as F

sys.path.append(str(Path.cwd().parent / "src"))

from carboncap import resolution as r
from carboncap.config import table
from carboncap.delta import upsert
from carboncap.quality import check, summarise

dbutils.widgets.text("run_label", "manual")
run_label = dbutils.widgets.get("run_label")


def silver(name):
    return spark.table(table("silver", name))


needed = ["facility_ownership", "company", "lei_child", "analyst_override", "emissions_monthly"]
missing = [n for n in needed if not spark.catalog.tableExists(table("silver", n))]
assert not missing, f"These silver tables don't exist yet: {missing}"

# COMMAND ----------

matches, shares = r.resolve(
    r.rows(silver("facility_ownership"), "source_id", "parent_entity_id", "owner_name", "owner_type", "owner_lei", "owner_permid", "owner_hq_country", "ownership_path"),
    r.rows(silver("company").where("is_active"), "company_id", "company_name", "ticker", "lei", "permid"),
    r.rows(silver("lei_child"), "parent_lei", "lei", "legal_name"),
    r.rows(silver("analyst_override"), "owner_entity_id", "owner_name", "decision", "company_id"),
)
match_df = r.to_frame(spark, matches, r.MATCH_SCHEMA)
share_df = r.to_frame(spark, shares, r.ATTRIBUTION_SCHEMA)

# COMMAND ----------

# Losing half of the matches at once is more likely a broken source than a changed world, so I stop
target = table("silver", "owner_company_match")
before = spark.table(target).where("status = 'accepted'").count() if spark.catalog.tableExists(target) else 0
accepted = sum(1 for m in matches if m["status"] == "accepted")
assert accepted >= 0.5 * before, f"This run accepts {accepted} owners and the last one accepted {before}, so I did not write it"

for df, name, keys, rules in [
    (match_df, "owner_company_match", ["owner_key"], r.match_rules()),
    (share_df, "facility_company_attribution", ["source_id", "company_id"], r.attribution_rules()),
]:
    checked = check(df, rules)
    bad = checked.where(F.size("_dq_errors") > 0).count()
    # My own code made these rows, so a bad one is a bug and not something to set aside
    assert bad == 0, f"{bad} rows for {name} break a rule"
    (summarise(checked, rules, name).withColumn("run_label", F.lit(run_label)).withColumn("checked_at", F.current_timestamp())
     .write.mode("append").option("mergeSchema", "true").saveAsTable(table("silver", "dq_results")))
    upsert(spark, checked.drop("_dq_errors"), table("silver", name), keys, delete_missing=True)
    print(f"{name}: {silver(name).count()} rows")

# COMMAND ----------

upsert(spark, r.coverage(silver("emissions_monthly"), silver("facility_company_attribution")), table("silver", "attribution_coverage"), ["subsector", "year"], delete_missing=True)

# The open cases for an analyst. Those with the most facilities come first when sorted by that column
spark.sql(f"""
    CREATE OR REPLACE VIEW {table('silver', 'owner_match_review')}
    COMMENT 'Owners that need a decision. Write the decision to research.analyst_overrides' AS
    SELECT m.owner_key, m.owner_name, m.facilities, m.method, m.score, c.ticker AS suggested_ticker, c.company_name AS suggested_company, m.company_id AS suggested_company_id, m.matched_name
    FROM {target} AS m LEFT JOIN {table('silver', 'company')} AS c ON m.company_id = c.company_id
    WHERE m.status = 'review'
""")

# COMMAND ----------

display(silver("owner_company_match").groupBy("method", "status").count().orderBy("method", "status"))
display(silver("attribution_coverage").where("months = 12").groupBy("has_owner_data").agg(
    F.round(F.sum("emissions_tco2e") / 1e6, 1).alias("emissions_mt"),
    F.round(F.sum("attributed_reported_tco2e") / 1e6, 1).alias("reported_mt"),
    F.round(F.sum("attributed_total_tco2e") / 1e6, 1).alias("total_mt"),
))
