# Databricks notebook source
# MAGIC %md
# MAGIC # Land the subsidiaries of my companies
# MAGIC
# MAGIC Data Factory starts this job in the same way as the price job and reads the same kind of summary for its audit row. I ask GLEIF for the children of every company that has an LEI and write one JSON line per company.

# COMMAND ----------

import json
import sys
from datetime import date
from pathlib import Path

import requests

sys.path.append(str(Path.cwd().parent / "src"))

from carboncap.config import LANDING, table
from carboncap.gleif import fetch_children

dbutils.widgets.text("landing_folder", "")
dbutils.widgets.text("watermark", "")

folder = dbutils.widgets.get("landing_folder").removeprefix("files/")
assert folder, "landing_folder is required"

# COMMAND ----------

user_agent = dbutils.secrets.get("kv-carboncap", "public-user-agent")
leis = [r.lei for r in spark.table(table("silver", "company")).where("lei IS NOT NULL").select("lei").distinct().orderBy("lei").collect()]
families = {lei: fetch_children(requests.get, lei, user_agent) for lei in leis}
rows = sum(len(children) for children in families.values())
print(f"{len(leis)} companies, {sum(1 for c in families.values() if c)} of them with children, {rows} children")
assert rows > 0, "GLEIF returned no children at all, so nothing was landed"

# COMMAND ----------

target = Path(LANDING, folder)
target.mkdir(parents=True, exist_ok=True)
with open(target / "gleif_children.json", "w", encoding="utf-8") as sink:
    for lei, children in families.items():
        sink.write(json.dumps({"parent_lei": lei, "data": children}, ensure_ascii=False) + "\n")

summary = Path(LANDING, "_summaries", folder)
summary.mkdir(parents=True, exist_ok=True)
(summary / "summary.json").write_text(json.dumps({"rows": rows, "watermark": date.today().isoformat(), "companies": len(leis)}))
