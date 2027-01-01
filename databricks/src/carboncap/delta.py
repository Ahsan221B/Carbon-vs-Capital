"""Small helpers for loading Delta tables so that a rerun gives the same result."""

from __future__ import annotations

from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F

CHANGE_COLUMNS = ("_deleted", "_cdc_operation", "_cdc_lsn", "_cdc_commit_at")
META = {"_row_hash", "_batch_id", "_source_file", "_ingested_at", "_updated_at", "_dq_warnings", *CHANGE_COLUMNS}


def latest_per_key(df: DataFrame, keys: list[str], order_by: list[str]) -> DataFrame:
    """Keep the newest version of each business key."""
    window = Window.partitionBy(*keys).orderBy(*[F.col(c).desc_nulls_last() for c in order_by])
    return df.withColumn("_rn", F.row_number().over(window)).where("_rn = 1").drop("_rn")


def hash_of(columns: list[str]) -> Column:
    """One hash over several columns. Null and empty text give different hashes."""
    parts = [F.coalesce(F.col(c).cast("string"), F.lit("\u0000")) for c in sorted(columns)]
    return F.sha2(F.concat_ws("\u0001", *parts), 256)


def with_row_hash(df: DataFrame) -> DataFrame:
    """Hash of the business columns, so a MERGE only touches rows that really changed."""
    return df.withColumn("_row_hash", hash_of([c for c in df.columns if c not in META]))


def upsert(spark: SparkSession, df: DataFrame, target: str, keys: list[str], delete_missing: bool = False) -> None:
    """Create the table on the first run, then merge changed rows into it.

    Change Data Feed is on from the first version, so gold can later read only what changed.
    Because unchanged rows are skipped, running the same load twice writes nothing the second time.
    """
    from delta.tables import DeltaTable

    source = with_row_hash(df).withColumn("_updated_at", F.current_timestamp())
    if not spark.catalog.tableExists(target):
        (source.limit(0).write.format("delta").option("delta.enableChangeDataFeed", "true").saveAsTable(target))
    condition = " AND ".join(f"t.`{k}` <=> s.`{k}`" for k in keys)
    merge = (
        DeltaTable.forName(spark, target).alias("t").merge(source.alias("s"), condition)
        .whenMatchedUpdateAll(condition="t._row_hash <> s._row_hash")
        .whenNotMatchedInsertAll()
    )
    if delete_missing:
        merge = merge.whenNotMatchedBySourceDelete()
    merge.execute()


def apply_changes(spark: SparkSession, changes: DataFrame, target: str, keys: list[str]) -> None:
    """Merge the newest state of each key into a current table, including deletes.

    `changes` has one row per key and a `_deleted` flag. A key that is already gone, or a row that
    is already the same, is left alone, so a rerun writes nothing.
    """
    from delta.tables import DeltaTable

    source = with_row_hash(changes).withColumn("_updated_at", F.current_timestamp())
    if not spark.catalog.tableExists(target):
        (source.drop(*CHANGE_COLUMNS).limit(0).write.format("delta").option("delta.enableChangeDataFeed", "true").saveAsTable(target))
    condition = " AND ".join(f"t.`{k}` <=> s.`{k}`" for k in keys)
    (
        DeltaTable.forName(spark, target).alias("t").merge(source.alias("s"), condition)
        .whenMatchedDelete(condition="s._deleted")
        .whenMatchedUpdateAll(condition="t._row_hash <> s._row_hash")
        .whenNotMatchedInsertAll(condition="NOT s._deleted")
        .execute()
    )


def current_version(spark: SparkSession, name: str) -> int:
    return spark.sql(f"DESCRIBE HISTORY {name} LIMIT 1").first()["version"]
