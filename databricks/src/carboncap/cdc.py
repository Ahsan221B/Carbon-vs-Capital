"""Turn change data capture rows into a current table and an SCD Type 2 history (FR10, FR11).

Bronze holds two kinds of rows for each research table. A full copy has the operation
`snapshot`, and every later change has `insert`, `update` or `delete`. Each row carries the log
sequence number (LSN) of its transaction, so I always order by what happened in the source and
never by when a file arrived. That makes late files and reruns harmless.
"""

from __future__ import annotations

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from .delta import hash_of

CDC_COLUMNS = ["_cdc_operation", "_cdc_lsn", "_cdc_seqval", "_cdc_commit_at"]
END_OF_TIME = "9999-12-31 00:00:00"
META = ["_batch_id", "_source_file", "_ingested_at"]


def _missing_from_full_copies(rows: DataFrame, keys: list[str]) -> DataFrame:
    """A full copy says nothing about deleted rows, so I add a delete for every known key it lacks."""
    copies = rows.where("_cdc_operation = 'snapshot'")
    headers = copies.groupBy("_cdc_lsn").agg(*[F.max(c).alias(c) for c in ["_cdc_commit_at", *META]])
    first_seen = rows.groupBy(*keys).agg(F.min("_cdc_lsn").alias("_first_lsn"))
    return (
        first_seen.join(headers, F.col("_first_lsn") < F.col("_cdc_lsn")).drop("_first_lsn")
        .join(copies.select(*keys, "_cdc_lsn"), [*keys, "_cdc_lsn"], "left_anti")
        .withColumn("_cdc_operation", F.lit("missing_from_full_copy"))
    )


def change_log(rows: DataFrame, keys: list[str]) -> DataFrame:
    """One row per key and transaction, with `_deleted` set when the row was gone afterwards.

    When one transaction touches a row several times, only its final state was ever visible to
    anyone, so only that state counts. Bronze still has every step.
    """
    # A failed run can land the same full copy twice. The newest one wins.
    newest = Window.partitionBy("_cdc_operation", "_cdc_lsn").orderBy(F.col("_ingested_at").desc(), F.col("_batch_id").desc())
    rows = (
        rows.withColumn("_newest_batch", F.first("_batch_id").over(newest))
        .where("_cdc_operation <> 'snapshot' OR _batch_id = _newest_batch").drop("_newest_batch")
    )
    events = rows.unionByName(_missing_from_full_copies(rows, keys), allowMissingColumns=True)
    # A full copy labelled with an LSN already contains the changes up to that LSN.
    # The log writes delete before insert when both share a sequence value.
    rank = F.expr("CASE _cdc_operation WHEN 'delete' THEN 0 WHEN 'insert' THEN 1 WHEN 'update' THEN 2 ELSE 3 END")
    order = Window.partitionBy(*keys, "_cdc_lsn").orderBy(
        F.col("_cdc_operation").isin("snapshot", "missing_from_full_copy").desc(),
        F.col("_cdc_seqval").desc_nulls_last(), rank.desc(), F.col("_ingested_at").desc(),
    )
    return (
        events.withColumn("_rn", F.row_number().over(order)).where("_rn = 1").drop("_rn", "_cdc_seqval")
        .withColumn("_deleted", F.col("_cdc_operation").isin("delete", "missing_from_full_copy"))
    )


def current_state(log: DataFrame, keys: list[str]) -> DataFrame:
    """The newest state of every key, including the deleted ones so that MERGE can remove them."""
    order = Window.partitionBy(*keys).orderBy(F.col("_cdc_lsn").desc())
    return log.withColumn("_rn", F.row_number().over(order)).where("_rn = 1").drop("_rn")


def scd2(log: DataFrame, keys: list[str], tracked: list[str]) -> DataFrame:
    """One row per version of each key, valid from `valid_from` up to but not including `valid_to`.

    A new version starts only when a tracked column really changed. The end of a version is the
    start of the next one, or the moment of the delete.
    """
    by_key = Window.partitionBy(*keys).orderBy("_cdc_lsn")
    changes = (
        log.withColumn("_state", F.when(F.col("_deleted"), F.lit("deleted")).otherwise(hash_of(tracked)))
        .withColumn("_before", F.coalesce(F.lag("_state").over(by_key), F.lit("deleted")))
        .where("_state <> _before")
    )
    return (
        changes.withColumn("valid_from", F.col("_cdc_commit_at"))
        .withColumn("valid_to", F.coalesce(F.lead("_cdc_commit_at").over(by_key), F.lit(END_OF_TIME).cast("timestamp")))
        .withColumn("is_current", F.lead("_cdc_lsn").over(by_key).isNull())
        .withColumn("opened_by", F.col("_cdc_operation"))
        .withColumn("closed_by", F.lead("_cdc_operation").over(by_key))
        .withColumn("valid_from_lsn", F.col("_cdc_lsn"))
        .where("NOT _deleted")
        .withColumn("version_key", F.sha2(F.concat_ws("|", *keys, "valid_from_lsn"), 256))
        .drop("_state", "_before", "_deleted", "_cdc_operation", "_cdc_lsn", "_cdc_commit_at")
    )


def log_from_change_feed(feed: DataFrame, history: DataFrame | None, keys: list[str]) -> DataFrame:
    """Shape a Delta change feed like a CDC change log, so `scd2` can be used for both.

    The Delta version plays the part of the LSN. The open version of every key in the feed joins
    in as its starting point, so only keys that changed are worked on.
    """
    events = (
        feed.where("_change_type <> 'update_preimage'")
        .withColumn("_cdc_operation", F.regexp_replace("_change_type", "_postimage", ""))
        .withColumn("_cdc_lsn", F.lpad(F.col("_commit_version").cast("string"), 20, "0"))
        .withColumn("_cdc_commit_at", F.col("_commit_timestamp"))
        .withColumn("_rank", F.when(F.col("_cdc_operation") == "delete", 0).otherwise(1))
        .drop("_change_type", "_commit_version", "_commit_timestamp")
    )
    if history is not None:
        start = history.where("is_current").join(events.select(*keys).distinct(), keys, "left_semi")
        start = (
            start.withColumn("_cdc_operation", F.col("opened_by")).withColumn("_cdc_lsn", F.col("valid_from_lsn"))
            .withColumn("_cdc_commit_at", F.col("valid_from")).withColumn("_rank", F.lit(2))
            .select(*[c for c in events.columns if c in {*history.columns, *CDC_COLUMNS, "_rank"}])
        )
        events = events.unionByName(start, allowMissingColumns=True)
    # A share that changes shows up as a delete and an insert in the same version. The insert wins.
    order = Window.partitionBy(*keys, "_cdc_lsn").orderBy(F.col("_rank").desc())
    return (
        events.withColumn("_rn", F.row_number().over(order)).where("_rn = 1").drop("_rn", "_rank")
        .withColumn("_deleted", F.col("_cdc_operation") == "delete")
    )


def log_from_table(current: DataFrame, version: int) -> DataFrame:
    """The starting point of a history: every row of the table as it is now, valid since it was loaded."""
    return (
        current.withColumn("_cdc_operation", F.lit("snapshot"))
        .withColumn("_cdc_lsn", F.lit(str(version).zfill(20))).withColumn("_cdc_commit_at", F.col("_ingested_at"))
        .withColumn("_deleted", F.lit(False))
    )
