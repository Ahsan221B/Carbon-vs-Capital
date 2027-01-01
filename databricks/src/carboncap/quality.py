"""Data quality rules that send bad rows to quarantine instead of dropping them (FR12)."""

from __future__ import annotations

from dataclasses import dataclass

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F


@dataclass(frozen=True)
class Rule:
    """A row passes when `passes` is true. Unknown (null) counts as a failure."""

    name: str
    passes: Column
    severity: str = "error"  # error: quarantine the row, warn: keep it and count it


def check(df: DataFrame, rules: list[Rule]) -> DataFrame:
    def failed(severity: str) -> Column:
        names = [
            F.when(F.coalesce(rule.passes, F.lit(False)), F.lit(None)).otherwise(F.lit(rule.name))
            for rule in rules if rule.severity == severity
        ]
        return F.array_compact(F.array(*names)) if names else F.array().cast("array<string>")

    return df.withColumn("_dq_errors", failed("error")).withColumn("_dq_warnings", failed("warn"))


def split(checked: DataFrame) -> tuple[DataFrame, DataFrame]:
    good = checked.where(F.size("_dq_errors") == 0).drop("_dq_errors")
    bad = checked.where(F.size("_dq_errors") > 0)
    return good, bad


def summarise(checked: DataFrame, rules: list[Rule], table_name: str) -> DataFrame:
    """One row per rule with the number of rows checked and failed."""
    counts = [
        # The sum over an empty table is null, but the number of failures is zero
        F.coalesce(F.sum(F.when(F.array_contains(F.concat("_dq_errors", "_dq_warnings"), rule.name), 1).otherwise(0)), F.lit(0)).alias(rule.name)
        for rule in rules
    ]
    totals = checked.agg(F.count(F.lit(1)).alias("rows_checked"), *counts)
    pairs = ", ".join(f"'{rule.name}', '{rule.severity}', `{rule.name}`" for rule in rules)
    return totals.select(
        F.lit(table_name).alias("table_name"), "rows_checked",
        F.expr(f"stack({len(rules)}, {pairs}) as (rule_name, severity, rows_failed)"),
    )
