"""Small helpers for loading Delta tables so that a rerun gives the same result."""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

META = {"_row_hash", "_batch_id", "_source_file", "_ingested_at", "_updated_at", "_dq_warnings"}


def latest_per_key(df: DataFrame, keys: list[str], order_by: list[str]) -> DataFrame:
    """Keep the newest version of each business key."""
    window = Window.partitionBy(*keys).orderBy(*[F.col(c).desc_nulls_last() for c in order_by])
    return df.withColumn("_rn", F.row_number().over(window)).where("_rn = 1").drop("_rn")


def with_row_hash(df: DataFrame) -> DataFrame:
    """Hash of the business columns, so a MERGE only touches rows that really changed."""
    columns = sorted(c for c in df.columns if c not in META)
    parts = [F.coalesce(F.col(c).cast("string"), F.lit("\u0000")) for c in columns]
    return df.withColumn("_row_hash", F.sha2(F.concat_ws("\u0001", *parts), 256))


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
