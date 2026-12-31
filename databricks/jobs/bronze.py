# Databricks notebook source
# MAGIC %md
# MAGIC # Landing to bronze
# MAGIC
# MAGIC First I unpack any Climate TRACE package that has not been unpacked yet. Then Auto Loader picks up the files that arrived since the last run, for every source, and appends them to bronze as they are.

# COMMAND ----------

import sys
from pathlib import Path

sys.path.append(str(Path.cwd().parent / "src"))

from carboncap.bronze import SOURCES, load_with_schema_retry
from carboncap.climate_trace import unpack
from carboncap.config import CATALOG, IN_SCOPE_SUBSECTORS, LANDING

spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.bronze.checkpoints COMMENT 'Auto Loader checkpoints and schemas'")

# COMMAND ----------

unpacked = Path(LANDING, "climate_trace_unpacked")
for package in sorted(Path(LANDING, "climate_trace").glob("ingest_date=*/run_id=*/*.zip")):
    done = unpacked / "_done" / f"{package.parent.name}.txt"
    if done.exists():
        continue
    counts = unpack(package, unpacked, IN_SCOPE_SUBSECTORS)
    done.parent.mkdir(parents=True, exist_ok=True)
    done.write_text(str(counts))
    print(package, counts)

# COMMAND ----------

results, errors = [], []
for source in SOURCES:
    if not any(Path(LANDING, source.folder).glob("ingest_date=*")):
        print(f"{source.target}: nothing has landed yet")
        continue
    try:
        rows = load_with_schema_retry(spark, source)
        results.append((source.target, rows))
        print(f"{source.target}: {rows} new rows")
    except Exception as error:
        errors.append(f"{source.target}: {error}"[:600])

# One broken source must not hold back the others, but the job still has to fail
assert not errors, "\n".join(errors)
