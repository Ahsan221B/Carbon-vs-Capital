# Databricks notebook source
# MAGIC %md
# MAGIC # Gold to Snowflake
# MAGIC
# MAGIC I copy the gold tables into `STAGING`, and then a DELETE and a MERGE bring `MARTS` to the same state (ADR 0002). Each table is one transaction. A table that hasn't changed since the last load is skipped. At the end the job compares Snowflake with gold and fails when they disagree.

# COMMAND ----------

import json
import sys
from pathlib import Path

import snowflake.connector
from cryptography.hazmat.primitives import serialization

sys.path.append(str(Path.cwd().parent / "src"))

from carboncap import snowflake as sf
from carboncap.config import table
from carboncap.delta import current_version

dbutils.widgets.text("account", "")
dbutils.widgets.text("tables", "")
dbutils.widgets.dropdown("force", "false", ["false", "true"])
# The account identifier is no secret, but it has no place in a public repo either
account = dbutils.widgets.get("account") or dbutils.secrets.get("kv-carboncap", "snowflake-account")
force = dbutils.widgets.get("force") == "true"
names = dbutils.widgets.get("tables").split() or list(sf.TABLES)
unknown = set(names) - set(sf.TABLES)
assert not unknown, f"I don't know these tables: {sorted(unknown)}"

pem = dbutils.secrets.get("kv-carboncap", "snowflake-loader-private-key")
key = serialization.load_pem_private_key(pem.encode(), None).private_bytes(
    serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
connection = snowflake.connector.connect(
    account=account, user=sf.LOADER_USER, private_key=key, role=sf.LOADER_ROLE, warehouse=sf.WAREHOUSE,
    database=sf.DATABASE, schema=sf.STAGING, session_parameters={"QUERY_TAG": "carboncap load", "TIMEZONE": "UTC"})
cursor = connection.cursor()

spark_options = {
    "host": f"{account}.snowflakecomputing.com", "sfuser": sf.LOADER_USER, "sfauthenticator": "snowflake_jwt",
    "pem_private_key": sf.key_body(pem), "sfrole": sf.LOADER_ROLE, "sfwarehouse": sf.WAREHOUSE,
    "sfdatabase": sf.DATABASE, "sfschema": sf.STAGING, "sftimezone": "UTC",
}

# COMMAND ----------

cursor.execute(sf.PROGRESS_SQL)
loaded = dict(cursor.execute(f"SELECT TABLE_NAME, GOLD_VERSION FROM {sf.PROGRESS}").fetchall())
summary = []
for name in names:
    source, keys = table("gold", name), sf.TABLES[name]
    version = current_version(spark, source)
    if loaded.get(name) == version and not force:
        summary.append((name, version, 0, 0, 0, "skipped, gold has not changed"))
        continue
    # Reading one fixed version means that a refresh in the middle of the load can't mix two states
    df = spark.read.option("versionAsOf", version).table(source).drop("_updated_at")
    columns = [(f.name, f.dataType.simpleString()) for f in df.schema]
    for schema in (sf.STAGING, sf.MARTS):
        cursor.execute(sf.create_sql(schema, name, columns, keys))
    cursor.execute(f"TRUNCATE TABLE {sf.full_name(sf.STAGING, name)}")
    (df.toDF(*[c.upper() for c in df.columns]).write.format("snowflake").mode("append")
     .options(**spark_options).option("dbtable", name.upper()).save())
    expected = df.count()
    staged = cursor.execute(f"SELECT COUNT(*) FROM {sf.full_name(sf.STAGING, name)}").fetchone()[0]
    assert staged == expected, f"{name}: gold has {expected} rows and staging has {staged}"
    try:
        for statement in sf.load_statements(name, [c for c, _ in columns], keys, staged):
            cursor.execute(statement)
            if statement.startswith("DELETE"):
                deleted = cursor.fetchone()[0]
            elif statement.startswith("MERGE"):
                inserted, updated = cursor.fetchone()[:2]
                cursor.execute(sf.progress_sql(), (name, version))
    except Exception:
        cursor.execute("ROLLBACK")
        raise
    cursor.execute(f"TRUNCATE TABLE {sf.full_name(sf.STAGING, name)}")
    summary.append((name, version, inserted, updated, deleted, "loaded"))
for row in summary:
    print("%-32s version %-4s inserted %-7s updated %-7s deleted %-7s %s" % row)

# COMMAND ----------

results = []
versions = dict(cursor.execute(f"SELECT TABLE_NAME, GOLD_VERSION FROM {sf.PROGRESS}").fetchall())
for check in sf.CHECKS:
    if check.table not in versions:
        continue
    gold = spark.read.option("versionAsOf", versions[check.table]).table(table("gold", check.table)).selectExpr(check.expression).first()[0]
    copy = cursor.execute(sf.check_sql(check, sf.full_name(sf.MARTS, check.table))).fetchone()[0]
    results.append((check.name, str(gold), str(copy), sf.agrees(check, gold, copy)))
connection.close()
display(spark.createDataFrame(results, "check string, gold string, snowflake string, passed boolean"))
failed = [r for r in results if not r[3]]
assert not failed, f"Snowflake does not add up to gold: {failed}"
print(f"{len(results)} checks against gold passed")

dbutils.notebook.exit(json.dumps({"tables": summary, "checks": results}))
