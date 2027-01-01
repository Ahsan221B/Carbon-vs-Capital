"""Build an SCD Type 2 history from the Delta Change Data Feed of a current table (FR11, FR13)."""

from __future__ import annotations

from collections.abc import Callable

from pyspark.sql import DataFrame, SparkSession

from . import cdc
from .delta import current_version, upsert

CONSUMER = "silver_history"


def last_version_read(spark: SparkSession, progress: str, source: str) -> int | None:
    spark.sql(f"CREATE TABLE IF NOT EXISTS {progress} (consumer STRING, source_table STRING, version BIGINT, updated_at TIMESTAMP) USING DELTA")
    row = spark.table(progress).where(f"consumer = '{CONSUMER}' AND source_table = '{source}'").first()
    return row["version"] if row else None


def save_version(spark: SparkSession, progress: str, source: str, version: int) -> None:
    spark.sql(f"""
        MERGE INTO {progress} AS t
        USING (SELECT '{CONSUMER}' AS consumer, '{source}' AS source_table, CAST({version} AS BIGINT) AS version) AS s
        ON t.consumer = s.consumer AND t.source_table = s.source_table
        WHEN MATCHED THEN UPDATE SET version = s.version, updated_at = current_timestamp()
        WHEN NOT MATCHED THEN INSERT (consumer, source_table, version, updated_at) VALUES (s.consumer, s.source_table, s.version, current_timestamp())
    """)


def history_from_feed(
    spark: SparkSession, source: str, target: str, progress: str, keys: list[str], tracked: list[str],
    prepare: Callable[[DataFrame], DataFrame],
) -> int:
    """Read only the versions of `source` I have not seen yet and turn them into history.

    The first run has no feed to start from, so it takes the table as it is. The history is written
    before the progress. If the job stops in between, the next run reads the same versions again,
    which changes nothing.
    """
    last, newest = last_version_read(spark, progress, source), current_version(spark, source)
    if last is None or not spark.catalog.tableExists(target):
        log = cdc.log_from_table(prepare(spark.sql(f"SELECT * FROM {source} VERSION AS OF {newest}")), newest)
        upsert(spark, cdc.scd2(log, keys, tracked), target, ["version_key"], delete_missing=True)
    elif newest > last:
        feed = (
            spark.read.option("readChangeFeed", "true").option("startingVersion", last + 1)
            .option("endingVersion", newest).table(source)
        )
        log = cdc.log_from_change_feed(prepare(feed), spark.table(target), keys)
        upsert(spark, cdc.scd2(log, keys, tracked), target, ["version_key"])
    save_version(spark, progress, source, newest)
    return newest
