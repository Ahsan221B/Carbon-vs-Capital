"""Gold: the metrics on top of the star schema (FR16, ADR 0021)."""

from __future__ import annotations

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

from .scope import CORE, OUTSIDE

MIN_PEERS = 5  # a percentile among fewer companies says nothing
WINDOWS = {30: 17, 90: 50, 365: 200}  # calendar days, and the trading days a window needs
TRADING_DAYS = 252
LARGEST_RISE, LARGEST_FALL = 5.0, 0.2  # price divided by the price of the day before
LONGEST_GAP = 10  # days without a price, more than any holiday
STALE = 7  # the first price of a window can be this many days older than its start


def full_years(emissions: DataFrame) -> DataFrame:
    """The calendar years with all twelve months."""
    return emissions.groupBy(F.year("month_start").alias("year")).agg(F.countDistinct("month_start").alias("_months")).where("_months = 12").select("year")


def change(value: str, by: str = "company_id") -> Column:
    """Relative change against the year right before. A missing year or a zero gives no value."""
    window = Window.partitionBy(by).orderBy("year")
    previous, year = F.lag(value).over(window), F.lag("year").over(window)
    return F.when((year == F.col("year") - 1) & (previous > 0), F.col(value) / previous - 1)


def company_carbon_annual(emissions: DataFrame, financials: DataFrame, companies: DataFrame) -> DataFrame:
    """Emissions, intensity, change and rank of every company in every full year."""
    years = full_years(emissions)
    rows = emissions.withColumn("year", F.year("month_start")).join(F.broadcast(years), "year")

    def tonnes(value: str) -> Column:
        return F.sum(value).cast("double")

    today = rows.where("is_listed").groupBy("company_id", "year").agg(
        tonnes("emissions_tco2e").alias("emissions_tco2e"), tonnes("emissions_reported_tco2e").alias("emissions_reported_tco2e"),
        tonnes("emissions_assumed_tco2e").alias("emissions_assumed_tco2e"), F.countDistinct("facility_key").alias("plants"))
    then = rows.where("is_listed AND owner_then_company_id > 0").groupBy(F.col("owner_then_company_id").alias("company_id"), "year").agg(
        tonnes("emissions_tco2e").alias("emissions_then_tco2e"), tonnes("emissions_reported_tco2e").alias("emissions_then_reported_tco2e"))
    spine = companies.where("is_listed").select("company_id").distinct().crossJoin(F.broadcast(years))
    money = financials.select("company_id", F.col("fiscal_year").alias("year"), "company_key", "revenue_usd", "revenue_tag")
    fit = companies.select("company_key", "sector_key", "scope_fit")
    # A company without any filing in a year still gets its row, with its newest version
    newest = companies.where("is_listed AND is_current").select("company_id", F.col("company_key").alias("_newest"))
    base = (
        spine.join(money, ["company_id", "year"], "left").join(newest, "company_id", "left")
        .withColumn("company_key", F.coalesce("company_key", "_newest")).drop("_newest").where("company_key IS NOT NULL")
        .join(fit, "company_key").join(today, ["company_id", "year"], "left").join(then, ["company_id", "year"], "left")
    )
    revenue = F.col("revenue_usd") / 1e6
    status = (
        F.when(F.col("scope_fit") == OUTSIDE, "outside_scope").when(F.col("emissions_then_tco2e").isNull(), "no_plants")
        .when(F.col("revenue_usd").isNull() | (F.col("revenue_usd") <= 0), "no_revenue").otherwise("ok"))
    out = base.withColumn("intensity_status", status).withColumns({
        "carbon_intensity": F.when(F.col("intensity_status") == "ok", F.col("emissions_then_tco2e") / revenue),
        "carbon_intensity_reported": F.when(F.col("intensity_status") == "ok", F.col("emissions_then_reported_tco2e") / revenue),
    }).withColumns({
        "emissions_change": change("emissions_tco2e"), "revenue_change": change("revenue_usd"), "carbon_intensity_change": change("carbon_intensity"),
        "assumed_share": F.when(F.col("emissions_tco2e") > 0, F.col("emissions_assumed_tco2e") / F.col("emissions_tco2e")),
    })
    ranked = (F.col("scope_fit") == CORE) & F.col("carbon_intensity").isNotNull()
    peers = Window.partitionBy("year", "sector_key", ranked)
    out = out.withColumn("sector_peers", F.when(ranked, F.count(F.lit(1)).over(peers)))
    return out.withColumn(
        "sector_percentile", F.when(F.col("sector_peers") >= MIN_PEERS, F.percent_rank().over(peers.orderBy("carbon_intensity")))
    ).select(
        "company_id", "year", "company_key", "sector_key", "scope_fit", "plants",
        "emissions_tco2e", "emissions_reported_tco2e", "emissions_assumed_tco2e", "assumed_share", "emissions_change",
        "emissions_then_tco2e", "revenue_usd", "revenue_tag", "revenue_change",
        "carbon_intensity", "carbon_intensity_reported", "intensity_status", "carbon_intensity_change", "sector_percentile", "sector_peers",
    )


def portfolio_carbon(holdings: DataFrame, carbon: DataFrame) -> DataFrame:
    """Weighted average carbon intensity of each portfolio, with the part of it that the number covers."""
    rows = holdings.select("portfolio_code", "date_key", "as_of_date", "company_id", "weight").join(
        carbon.select("company_id", "year", "carbon_intensity", "scope_fit"), "company_id")
    covered = F.col("carbon_intensity").isNotNull()
    core = covered & (F.col("scope_fit") == CORE)

    def total(value: Column) -> Column:
        # Decimals, so that the order of the companies can't change the last digit
        return F.coalesce(F.sum(value.cast("decimal(28,12)")).cast("double"), F.lit(0.0))

    def average(rule: Column) -> Column:
        weight = total(F.when(rule, F.col("weight")))
        return F.when(weight > 0, total(F.when(rule, F.col("weight") * F.col("carbon_intensity"))) / weight)

    return rows.groupBy("portfolio_code", "date_key", "as_of_date", "year").agg(
        average(covered).alias("weighted_carbon_intensity"), (100 * total(F.when(covered, F.col("weight")))).alias("covered_weight_pct"),
        average(core).alias("weighted_carbon_intensity_core"), (100 * total(F.when(core, F.col("weight")))).alias("core_weight_pct"),
        F.count(F.lit(1)).alias("companies"), F.sum(F.when(covered, 1).otherwise(0)).alias("companies_covered"),
    )


def price_performance(prices: DataFrame) -> DataFrame:
    """Returns and volatility for every company and trading day, over windows of calendar days."""
    by_day = Window.partitionBy("company_id").orderBy("_day")
    rows = prices.select("company_id", "date_key", "trade_date", "adj_close", F.datediff("trade_date", F.lit("1970-01-01")).alias("_day"))
    rows = rows.withColumn("_ratio", F.col("adj_close") / F.lag("adj_close").over(by_day)).withColumn("_gap", F.col("_day") - F.lag("_day").over(by_day))
    rows = rows.withColumn("_log", F.log("_ratio")).withColumn(
        "_broken", F.when((F.col("_ratio") > LARGEST_RISE) | (F.col("_ratio") < LARGEST_FALL) | (F.col("_gap") > LONGEST_GAP), 1).otherwise(0))
    out = rows
    for days, needed in WINDOWS.items():
        inside = by_day.rangeBetween(-days + 1, 0)
        before = by_day.rangeBetween(-days - STALE, -days)
        # The numbers are rounded, because the last digits of a standard deviation depend on the machine
        out = out.withColumns({
            "_start": F.last("adj_close").over(before), "_count": F.count("_log").over(inside),
            "_bad": F.sum("_broken").over(inside), "_sd": F.stddev_samp("_log").over(inside),
        }).withColumn(
            f"price_status_{days}d", F.when(F.col("_start").isNull() & (F.col("_bad") == 0) | (F.col("_count") < needed) & (F.col("_bad") == 0), "too_short")
            .when(F.col("_bad") > 0, "broken_prices").otherwise("ok")
        ).withColumns({
            f"return_{days}d": F.when(F.col(f"price_status_{days}d") == "ok", F.round(F.col("adj_close") / F.col("_start") - 1, 8)),
            f"volatility_{days}d": F.when(F.col(f"price_status_{days}d") == "ok", F.round(F.col("_sd") * F.sqrt(F.lit(TRADING_DAYS)), 8)),
        }).drop("_start", "_count", "_bad", "_sd")
    return out.select(
        "company_id", "date_key", "trade_date", "adj_close", F.round(F.col("_ratio") - 1, 8).alias("return_1d"),
        *[f"{name}_{days}d" for days in WINDOWS for name in ("return", "volatility", "price_status")],
    )
