"""Calculate again only what changed in the tables below (FR17, ADR 0019)."""

from __future__ import annotations

from collections.abc import Iterable

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from .delta import apply_changes, current_version, upsert
from .history import last_version_read, save_version


class Feed:
    """The change feeds that some gold tables read together, and how far they have read each of them."""

    def __init__(self, spark: SparkSession, progress: str, targets: list[str]) -> None:
        self.spark, self.progress, self.consumer = spark, progress, targets[0]
        # Without its target the progress means nothing, for example after somebody dropped the table
        self.complete = all(spark.catalog.tableExists(t) for t in targets)
        self.seen: dict[str, int] = {}

    def changed(self, source: str, key: str) -> set | None:
        """The keys that changed in `source` since the last run. None means that I can't know, so everything counts.

        The newest version is noted before the table is read. A change that arrives in between is
        read twice, and that does no harm.
        """
        newest = current_version(self.spark, source)
        self.seen[source] = newest
        last = last_version_read(self.spark, self.progress, source, self.consumer)
        if not self.complete or last is None or newest < last:
            return None
        if newest == last:
            return set()
        try:
            feed = (
                self.spark.read.option("readChangeFeed", "true").option("startingVersion", last + 1)
                .option("endingVersion", newest).table(source)
            )
            return {r[0] for r in feed.select(key).distinct().collect()}
        except Exception as error:  # the feed is deleted after some time, and gold can always be rebuilt
            print(f"No change feed for {source} from version {last + 1}, so I calculate everything: {str(error)[:200]}")
            return None

    def done(self) -> None:
        """Remember what was read. Call this only after the table is written and checked."""
        for source, version in self.seen.items():
            save_version(self.spark, self.progress, source, version, self.consumer)


def combine(*keys: set | None) -> set | None:
    """All keys together. One unknown makes everything unknown."""
    return None if any(k is None for k in keys) else set().union(*keys)


def only(df: DataFrame, column: str, values: Iterable | None) -> DataFrame:
    """The rows for these keys, or all rows when the keys are unknown."""
    if values is None:
        return df
    spark, kind = df.sparkSession, df.schema[column].dataType.simpleString()
    return df.join(F.broadcast(spark.createDataFrame([(v,) for v in values], f"{column} {kind}")), column, "left_semi")


def replace_part(spark: SparkSession, df: DataFrame, target: str, keys: list[str], column: str, values: set | None) -> None:
    """Merge new rows for some values of `column`, and delete the rows of those values that no longer exist.

    Rows for other values stay as they are. When the values are unknown, `df` is the whole table.
    """
    if values is None:
        upsert(spark, df, target, keys, delete_missing=True)
        return
    if not values:
        return
    gone = only(spark.table(target), column, values).select(*keys).join(df.select(*keys), keys, "left_anti")
    changes = df.withColumn("_deleted", F.lit(False)).unionByName(gone.withColumn("_deleted", F.lit(True)), allowMissingColumns=True)
    apply_changes(spark, changes, target, keys)
