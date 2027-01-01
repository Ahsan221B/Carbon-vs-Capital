"""Gold: dimensions and facts of the star schema (FR15, ADR 0019 and ADR 0020).

Every function takes DataFrames and returns a DataFrame, so the tests run without Azure. Reading,
writing and the order of the tables are in jobs/gold.py.
"""

from __future__ import annotations

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

from .config import WITHOUT_OWNERS
from .scope import scope_fit

BEGINNING = "1900-01-01"
END_OF_TIME = "9999-12-31"
FIRST_DAY, LAST_DAY = "2019-01-01", "2030-12-31"
TEST_TICKER_PREFIX = "ZZ"  # the made up company that I used to prove CDC in Phase 3

# The fixed members of dim_company for emissions without a listed owner
NO_LISTED_OWNER, OWNER_UNKNOWN = 0, -1
NO_LISTED_KEY, UNKNOWN_KEY = "no_listed_owner", "owner_unknown"
NO_SECTOR = "not_applicable"

TONNES = "decimal(20,6)"

SECTORS = {
    "power_and_utilities": ("Power and utilities", 1), "oil_and_gas": ("Oil and gas", 2),
    "metals_and_mining": ("Metals and mining", 3), "chemicals": ("Chemicals", 4),
    "cement_and_building_materials": ("Cement and building materials", 5), "other": ("Other", 6),
    NO_SECTOR: ("No listed company", 7),
}
# Only the countries that can occur today. The job stops when a new one turns up
COUNTRIES = {"USA": ("US", "United States"), "GBR": ("GB", "United Kingdom"), "IRL": ("IE", "Ireland"), "NLD": ("NL", "Netherlands"), "CHE": ("CH", "Switzerland")}


def date_key(column: str | Column) -> Column:
    return F.date_format(column, "yyyyMMdd").cast("int")


# ---------- Dimensions ----------

def dim_date(spark) -> DataFrame:
    days = spark.sql(f"SELECT explode(sequence(DATE'{FIRST_DAY}', DATE'{LAST_DAY}', INTERVAL 1 DAY)) AS date")
    return days.select(
        date_key("date").alias("date_key"), "date", F.year("date").alias("year"), F.quarter("date").alias("quarter"),
        F.month("date").alias("month"), F.date_format("date", "MMMM").alias("month_name"),
        F.trunc("date", "month").alias("month_start"), F.dayofmonth("date").alias("day"),
        F.weekday("date").alias("weekday_number"), F.date_format("date", "EEEE").alias("weekday_name"),
        (F.weekday("date") >= 5).alias("is_weekend"), (F.col("date") == F.last_day("date")).alias("is_month_end"),
    )


def dim_sector(spark) -> DataFrame:
    return spark.createDataFrame([(k, name, order) for k, (name, order) in SECTORS.items()], "sector_key string, sector_name string, sort_order int")


def dim_country(spark) -> DataFrame:
    return spark.createDataFrame([(k, two, name) for k, (two, name) in COUNTRIES.items()], "country_key string, iso2 string, country_name string")


def dim_facility(facility: DataFrame, ownership: DataFrame) -> DataFrame:
    owned = ownership.select("source_id").distinct().withColumn("has_owner_data", F.lit(True))
    return facility.join(owned, "source_id", "left").select(
        F.col("source_id").alias("facility_key"), F.col("source_name").alias("facility_name"), F.col("source_type").alias("facility_type"),
        F.col("sector").alias("source_sector"), "subsector", F.col("iso3_country").alias("country_key"), "latitude", "longitude",
        "is_facility", F.coalesce("has_owner_data", F.lit(False)).alias("has_owner_data"), "ct_release",
    )


def dim_company(history: DataFrame) -> DataFrame:
    """All versions of every company, with the first one stretched back to the beginning of time."""
    spark = history.sparkSession
    history = history.where(~F.col("ticker").startswith(TEST_TICKER_PREFIX))
    kinds = [tuple(r) for r in history.select("ticker", "sector", "sic").distinct().collect()]
    fit = spark.createDataFrame([(*k, *scope_fit(*k)) for k in kinds], "ticker string, sector string, _sic string, scope_fit string, scope_reason string")
    first = F.row_number().over(Window.partitionBy("company_id").orderBy("valid_from", "valid_from_lsn")) == 1
    iso3 = F.create_map(*[F.lit(x) for three, (two, _) in COUNTRIES.items() for x in (two, three)])
    versions = history.join(F.broadcast(fit), (history.sic.eqNullSafe(fit["_sic"])) & (history.ticker == fit.ticker) & (history.sector == fit.sector)).drop(fit.ticker).drop(fit.sector).select(
        F.substring("version_key", 1, 16).alias("company_key"), "company_id", "ticker", "company_name", "cik", "prior_cik", "lei", "isin", "sic",
        F.col("sector").alias("sector_key"), iso3[F.col("legal_country")].alias("country_key"),
        "scope_fit", "scope_reason", "is_active", F.lit(True).alias("is_listed"),
        F.when(first, F.lit(BEGINNING).cast("timestamp")).otherwise(F.col("valid_from")).alias("valid_from"), "valid_to", "is_current",
        F.col("valid_from").alias("recorded_from"),
    )
    fixed = spark.createDataFrame([
        (NO_LISTED_KEY, NO_LISTED_OWNER, "No listed owner", "The source knows the owners, and none of them is a company I follow"),
        (UNKNOWN_KEY, OWNER_UNKNOWN, "Owner unknown", "The source names no owner"),
    ], "company_key string, company_id int, company_name string, scope_reason string").withColumns({
        "sector_key": F.lit(NO_SECTOR), "is_active": F.lit(True), "is_listed": F.lit(False), "is_current": F.lit(True), "scope_fit": F.lit("outside"),
        "valid_from": F.lit(BEGINNING).cast("timestamp"), "valid_to": F.lit(END_OF_TIME).cast("timestamp"),
    })
    return versions.unionByName(fixed, allowMissingColumns=True)


def with_version(facts: DataFrame, companies: DataFrame, day: Column, company: str = "company_id", key: str = "company_key") -> DataFrame:
    """Add the key of the company version that was valid at the end of `day`.

    A fact without a valid version, for example a price from after a company left the universe,
    drops out. The checks in `reconcile` would show it if that happened by mistake.
    """
    end_of_day = F.date_add(day, 1).cast("timestamp")
    versions = F.broadcast(companies.select(
        F.col("company_id").alias("_id"), F.col("company_key").alias("_key"), F.col("valid_from").alias("_from"), F.col("valid_to").alias("_to")))
    match = (F.col(company) == F.col("_id")) & (F.col("_from") < end_of_day) & (F.col("_to") >= end_of_day)
    return facts.join(versions, match).withColumn(key, F.col("_key")).drop("_id", "_key", "_from", "_to")


# ---------- Deals ----------

def ownership_deal(deals: DataFrame, attribution: DataFrame, ownership: DataFrame, company: DataFrame) -> DataFrame:
    """One row per plant that changed hands, from the list of deals (ADR 0020).

    A deal counts only for plants that the source already gives to the buyer. A plant is named by
    its number, or by a word in its ownership path when a whole group was sold.
    """
    ticker = company.select("company_id", "ticker")
    named = deals.where("source_ids IS NOT NULL").withColumn("source_id", F.explode(F.split("source_ids", " ").cast("array<bigint>")))
    by_path = deals.where("path_contains IS NOT NULL").join(ownership.select("source_id", "ownership_path"), F.col("ownership_path").contains(F.col("path_contains")))
    plants = named.unionByName(by_path.drop("ownership_path")).distinct()
    buyer, seller = ticker.toDF("company_id", "buyer_ticker"), ticker.toDF("seller_company_id", "seller_ticker")
    return (
        plants.join(buyer, "buyer_ticker").join(seller, "seller_ticker", "left")
        .join(attribution.select("source_id", "company_id"), ["source_id", "company_id"])
        .select("deal_id", F.col("source_id").alias("facility_key"), "company_id", F.coalesce("seller_company_id", F.lit(NO_LISTED_OWNER)).alias("seller_company_id"),
                "seller_name", F.to_date("closed_on").alias("closed_on"), F.to_date("first_month").alias("first_month"), "note", "source_url")
    )


# ---------- Facts ----------

def fact_emissions_monthly(emissions: DataFrame, attribution: DataFrame, ownership: DataFrame, companies: DataFrame, deals: DataFrame) -> DataFrame:
    """Plant, owner and month. The rows of one plant and month add up to the emissions in silver."""
    plants = emissions.select(
        F.col("source_id").alias("facility_key"), F.col("month_start"), F.col("subsector").alias("_subsector"),
        F.col("emissions_tco2e").cast(TONNES).alias("_total"), "ct_release")
    shares = attribution.select(F.col("source_id").alias("facility_key"), "company_id", "share_reported", "share_assumed")
    zero = F.lit(0).cast(TONNES)
    owned = plants.join(shares, "facility_key").select(
        "facility_key", "month_start", "company_id", "ct_release", "share_reported", "share_assumed", F.lit(0.0).alias("share_unattributed"),
        (F.col("_total").cast("double") * F.col("share_reported")).cast(TONNES).alias("emissions_reported_tco2e"),
        (F.col("_total").cast("double") * F.col("share_assumed")).cast(TONNES).alias("emissions_assumed_tco2e"),
        zero.alias("emissions_unattributed_tco2e"),
    )
    # The rest is what the listed companies leave over, so rounding can't open a gap to silver
    given = owned.groupBy("facility_key", "month_start").agg(
        F.sum(F.col("emissions_reported_tco2e") + F.col("emissions_assumed_tco2e")).alias("_given"))
    share_given = shares.groupBy("facility_key").agg(F.sum(F.col("share_reported") + F.col("share_assumed")).alias("_share"))
    known = ownership.select(F.col("source_id").alias("facility_key")).distinct().withColumn("_known", F.lit(True))
    rest = (
        plants.join(given, ["facility_key", "month_start"], "left").join(share_given, "facility_key", "left").join(known, "facility_key", "left")
        # Shares have six digits, so up to a millionth can be left over where nothing is
        .where("_share IS NULL OR _share < 0.99999")
        .select(
            "facility_key", "month_start",
            F.when(F.col("_known") & ~F.col("_subsector").isin(WITHOUT_OWNERS), NO_LISTED_OWNER).otherwise(OWNER_UNKNOWN).alias("company_id"), "ct_release",
            F.lit(0.0).alias("share_reported"), F.lit(0.0).alias("share_assumed"), F.round(1 - F.coalesce("_share", F.lit(0.0)), 6).alias("share_unattributed"),
            zero.alias("emissions_reported_tco2e"), zero.alias("emissions_assumed_tco2e"),
            (F.col("_total") - F.coalesce("_given", zero)).cast(TONNES).alias("emissions_unattributed_tco2e"),
        )
    )
    sold = deals.select("facility_key", "company_id", "seller_company_id", "first_month", "deal_id")
    rows = owned.unionByName(rest).join(F.broadcast(sold), ["facility_key", "company_id"], "left")
    before = F.coalesce(F.col("month_start") < F.col("first_month"), F.lit(False))
    rows = rows.withColumn("owner_then_company_id", F.when(before, F.col("seller_company_id")).otherwise(F.col("company_id")))
    rows = with_version(rows, companies, F.last_day("month_start"))
    rows = with_version(rows, companies, F.last_day("month_start"), "owner_then_company_id", "owner_then_company_key")
    return rows.select(
        "facility_key", "company_id", "company_key", date_key("month_start").alias("date_key"), "month_start", "owner_then_company_id", "owner_then_company_key",
        (F.col("company_id") > 0).alias("is_listed"), before.alias("is_before_deal"), F.when(before, F.col("deal_id")).alias("deal_id"),
        "share_reported", "share_assumed", "share_unattributed",
        "emissions_reported_tco2e", "emissions_assumed_tco2e", "emissions_unattributed_tco2e",
        (F.col("emissions_reported_tco2e") + F.col("emissions_assumed_tco2e") + F.col("emissions_unattributed_tco2e")).cast(TONNES).alias("emissions_tco2e"),
        "ct_release",
    )


MONEY = ["revenue_usd", "net_income_usd", "total_assets_usd", "total_liabilities_usd", "equity_usd", "capex_usd"]


def fact_company_financials_annual(financials: DataFrame, companies: DataFrame) -> DataFrame:
    """One row per company and fiscal year, from the current SEC number or from the one before it.

    Of the two, the one with revenue wins, and then the current one. All columns of a year come
    from the same filing, so a balance sheet never gets mixed with the revenue of another filer.
    """
    years = financials.select("fiscal_year").distinct()
    spine = with_version(
        companies.where("is_listed").select("company_id").distinct().crossJoin(years), companies, F.make_date("fiscal_year", F.lit(12), F.lit(31)))
    numbers = spine.join(companies.select("company_key", "cik", "prior_cik"), "company_key")
    asked = numbers.select("company_id", "company_key", "fiscal_year", F.posexplode(F.array("cik", "prior_cik")).alias("_order", "cik")).where("cik IS NOT NULL")
    best = Window.partitionBy("company_id", "fiscal_year").orderBy(F.col("revenue_usd").isNull(), "_order")
    return (
        asked.join(financials, ["cik", "fiscal_year"]).withColumn("_rn", F.row_number().over(best)).where("_rn = 1")
        .select("company_id", "fiscal_year", "company_key", (F.col("fiscal_year") * 10000 + 1231).alias("date_key"), "period_end", *MONEY,
                "revenue_tag", "currency", F.col("cik").alias("source_cik"), (F.col("_order") > 0).alias("is_from_prior_cik"))
    )


def fact_price_daily(prices: DataFrame, companies: DataFrame) -> DataFrame:
    """One row per company and trading day.

    A company that changed its ticker can have prices under both. The ticker it had on that day
    wins, and another one only fills a gap.
    """
    versions = companies.where("is_listed").select("company_id", "company_key", "ticker")
    rows = with_version(prices.join(F.broadcast(versions.select("ticker", "company_id").distinct()), "ticker"), companies, F.col("trade_date"))
    rows = rows.join(F.broadcast(versions.select("company_key", F.col("ticker").alias("_valid"))), "company_key")
    best = Window.partitionBy("company_id", "trade_date").orderBy((F.col("ticker") != F.col("_valid")), "ticker")
    return rows.withColumn("_rn", F.row_number().over(best)).where("_rn = 1").select(
        "company_id", date_key("trade_date").alias("date_key"), "company_key", "trade_date", "ticker",
        "open", "high", "low", "close", "adj_close", "volume", "currency",
    )


def fact_portfolio_holdings(holdings: DataFrame, companies: DataFrame) -> DataFrame:
    total = F.sum(F.col("weight_pct").cast("decimal(18,10)")).over(Window.partitionBy("portfolio_code", "as_of_date"))
    return with_version(holdings, companies, F.col("as_of_date")).select(
        "portfolio_code", "company_id", date_key("as_of_date").alias("date_key"), "company_key", "as_of_date", "weight_pct",
        # Stored weights have six digits, so they add up to a little less than 100
        F.round(F.col("weight_pct") / total.cast("double"), 10).alias("weight"),
    )


# ---------- Checks ----------

def reconcile(spark, silver, gold) -> DataFrame:
    """Gold against silver. `silver` and `gold` give a table for a name."""
    rows = []

    def compare(name: str, unit: str, expected: DataFrame, actual: DataFrame, tolerance: float) -> None:
        """Both sides have a column `period` and a column `value`."""
        joined = expected.select("period", F.col("value").cast("double").alias("s")).join(
            actual.select("period", F.col("value").cast("double").alias("g")), "period", "full")
        for r in joined.fillna(0.0).collect():
            rows.append((name, str(r["period"]), unit, r["s"], r["g"], r["g"] - r["s"], abs(r["g"] - r["s"]) <= tolerance))

    emissions, fact = silver("emissions_monthly"), gold("fact_emissions_monthly")
    year = F.year("month_start").alias("period")
    compare("emissions_total", "tCO2e", emissions.groupBy(year).agg(F.sum("emissions_tco2e").alias("value")), fact.groupBy(year).agg(F.sum("emissions_tco2e").alias("value")), 1.0)
    coverage = silver("attribution_coverage")
    for column, measure in [("attributed_reported_tco2e", "emissions_reported_tco2e"), ("attributed_total_tco2e", "emissions_reported_tco2e + emissions_assumed_tco2e")]:
        compare(column.replace("_tco2e", ""), "tCO2e", coverage.groupBy(F.col("year").alias("period")).agg(F.sum(column).alias("value")),
                fact.groupBy(year).agg(F.sum(F.expr(measure)).alias("value")), 1.0)
    compare("plants_and_months", "rows", emissions.groupBy(year).agg(F.count(F.lit(1)).alias("value")),
            fact.select("facility_key", "month_start").distinct().groupBy(year).agg(F.count(F.lit(1)).alias("value")), 0)

    # A company that left the universe keeps its old rows in gold, so only current ones are compared
    companies = gold("dim_company").where("is_listed")
    current = companies.where("is_current").select("company_id")
    numbers = companies.join(current, "company_id").select(F.explode(F.array("cik", "prior_cik")).alias("cik")).where("cik IS NOT NULL").distinct()
    fiscal = F.col("fiscal_year").alias("period")
    compare("revenue", "USD", silver("company_financials_annual").join(numbers, "cik", "left_semi").groupBy(fiscal).agg(F.sum("revenue_usd").alias("value")),
            gold("fact_company_financials_annual").join(current, "company_id").groupBy(fiscal).agg(F.sum("revenue_usd").alias("value")), 1.0)

    traded = F.year("trade_date").alias("period")
    tickers = companies.join(current, "company_id").select("company_id", "ticker").distinct()
    prices, priced = silver("price_daily"), gold("fact_price_daily").join(current, "company_id")
    compare("price_days", "rows", prices.join(tickers, "ticker").select("company_id", "trade_date").distinct().groupBy(traded).agg(F.count(F.lit(1)).alias("value")),
            priced.groupBy(traded).agg(F.count(F.lit(1)).alias("value")), 0)
    compare("adjusted_close", "USD", prices.join(priced.select("ticker", "trade_date"), ["ticker", "trade_date"]).groupBy(traded).agg(F.sum("adj_close").alias("value")),
            priced.groupBy(traded).agg(F.sum("adj_close").alias("value")), 0.01)
    held = F.col("portfolio_code").alias("period")
    compare("portfolio_weight", "percent", silver("portfolio_holding").groupBy(held).agg(F.sum("weight_pct").alias("value")),
            gold("fact_portfolio_holdings").groupBy(held).agg(F.sum("weight_pct").alias("value")), 0.000001)
    return spark.createDataFrame(rows, "check_name string, period string, unit string, silver_value double, gold_value double, difference double, passed boolean")


def broken_keys(table: DataFrame, keys: list[str], parents: dict[str, tuple[DataFrame, str]] | None = None) -> list[str]:
    """Keys that are empty or not unique, and foreign keys that lead nowhere. An empty list is good."""
    found = []
    if table.where(" OR ".join(f"{k} IS NULL" for k in keys)).limit(1).count():
        found.append(f"empty key in {keys}")
    if table.groupBy(*keys).count().where("count > 1").limit(1).count():
        found.append(f"{keys} is not unique")
    for column, (parent, key) in (parents or {}).items():
        orphans = table.select(column).distinct().join(parent.select(F.col(key).alias(column)), column, "left_anti")
        if orphans.limit(1).count():
            found.append(f"{column} without a match in its dimension")
    return found
