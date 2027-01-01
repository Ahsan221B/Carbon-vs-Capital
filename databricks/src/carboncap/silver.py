"""Silver: typed, cleaned and deduplicated tables.

Every function takes DataFrames and returns a DataFrame, so I can test them on my laptop
without Azure. Reading, checking and writing happen in jobs/silver.py.
"""

from __future__ import annotations

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F
from pyspark.sql import types as T

from .config import IN_SCOPE_SUBSECTORS
from .delta import latest_per_key
from .quality import Rule

LEI_PATTERN = r"^[A-Z0-9]{18}[0-9]{2}$"
PLACEHOLDERS = ["not applicable", "not found", "unknown", "n/a", ""]


def number(name: str) -> Column:
    return F.expr(f"try_cast(`{name}` as double)")


def clean_text(name: str) -> Column:
    """Trim, collapse spaces, and turn empty strings and placeholder words into null."""
    text = F.trim(F.regexp_replace(F.col(name), r"\s+", " "))
    return F.when(F.lower(text).isin(PLACEHOLDERS), F.lit(None)).otherwise(text)


def release_from_file() -> Column:
    return F.regexp_replace(F.regexp_extract("_source_file", r"_v(\d+_\d+_\d+)\.csv", 1), "_", ".")


def newest_batch(bronze: DataFrame) -> DataFrame:
    """For sources that arrive as complete packages, only the newest package counts."""
    newest = bronze.orderBy(F.col("_ingested_at").desc(), F.col("_batch_id").desc()).limit(1).select("_batch_id")
    return bronze.join(newest, "_batch_id", "left_semi")


# ---------- Climate TRACE ----------

OWNERSHIP_KEYS = ["source_id", "parent_entity_id", "ownership_route"]
OWNERSHIP_TRACKED = ["share_pct", "owner_name", "owner_type", "owner_lei", "owner_permid", "owner_hq_country", "chain_links", "immediate_owner_name"]


def emissions_monthly(bronze: DataFrame) -> DataFrame:
    typed = bronze.where("gas = 'co2e_100yr' AND temporal_granularity = 'month'").select(
        F.expr("try_cast(source_id as bigint)").alias("source_id"),
        F.to_date(F.substring("start_time", 1, 10)).alias("month_start"),
        F.col("subsector"),
        number("emissions_quantity").alias("emissions_tco2e"),
        number("activity").alias("activity"), clean_text("activity_units").alias("activity_units"),
        number("capacity").alias("capacity"), clean_text("capacity_units").alias("capacity_units"),
        release_from_file().alias("ct_release"),
        "_batch_id", "_source_file", "_ingested_at",
    )
    return latest_per_key(typed, ["source_id", "month_start"], ["_ingested_at", "_source_file"])


def emissions_rules() -> list[Rule]:
    return [
        Rule("source_id_present", F.col("source_id").isNotNull()),
        Rule("month_present", F.col("month_start").isNotNull()),
        Rule("emissions_present", F.col("emissions_tco2e").isNotNull()),
        Rule("emissions_not_negative", F.col("emissions_tco2e") >= 0),
        Rule("subsector_in_scope", F.col("subsector").isin(IN_SCOPE_SUBSECTORS)),
    ]


def facility(bronze: DataFrame) -> DataFrame:
    typed = bronze.select(
        F.expr("try_cast(source_id as bigint)").alias("source_id"),
        clean_text("source_name").alias("source_name"), clean_text("source_type").alias("source_type"),
        "sector", "subsector", F.upper("iso3_country").alias("iso3_country"),
        number("lat").alias("latitude"), number("lon").alias("longitude"),
        F.col("geometry_ref").isNull().alias("is_facility"),
        release_from_file().alias("ct_release"), F.col("start_time").alias("_start"),
        "_batch_id", "_source_file", "_ingested_at",
    )
    return latest_per_key(typed, ["source_id"], ["_ingested_at", "_start"]).drop("_start")


def facility_rules() -> list[Rule]:
    return [
        Rule("source_id_present", F.col("source_id").isNotNull()),
        Rule("name_present", F.col("source_name").isNotNull()),
        Rule("country_is_iso3", F.col("iso3_country").rlike("^[A-Z]{3}$")),
        Rule("coordinates_valid", F.col("latitude").between(-90, 90) & F.col("longitude").between(-180, 180), "warn"),
    ]


def facility_ownership(bronze: DataFrame, facilities: DataFrame) -> DataFrame:
    """One row per facility and ownership path. Shares stay null when the source doesn't know them."""
    lei, permid = F.upper(clean_text("parent_lei")), clean_text("parent_permid")
    typed = newest_batch(bronze).where(F.col("ownership_path").isNotNull()).select(
        F.expr("try_cast(source_id as bigint)").alias("source_id"),
        F.sha2(F.concat_ws("|", "source_id", "parent_entity_id", "ownership_path"), 256).alias("ownership_key"),
        F.col("source_subsector").alias("subsector"),
        clean_text("parent_name").alias("owner_name"), "parent_entity_id",
        clean_text("parent_entity_type").alias("owner_type"),
        F.when(lei.rlike(LEI_PATTERN), lei).alias("owner_lei"),
        F.when(permid.rlike("^[0-9]{10}$"), permid).alias("owner_permid"),
        clean_text("parent_headquarter_country").alias("owner_hq_country"),
        number("overall_share_percent").alias("share_pct"),
        (F.size(F.split("ownership_path", r"\s*->\s*")) - 1).alias("chain_links"),
        F.col("ownership_path"),
        clean_text("immediate_source_owner").alias("immediate_owner_name"),
        release_from_file().alias("ct_release"),
        "_batch_id", "_source_file", "_ingested_at",
    )
    latest = latest_per_key(typed, ["ownership_key"], ["_ingested_at"])
    known = facilities.select("source_id", F.lit(True).alias("facility_exists"))
    return latest.join(known, "source_id", "left").withColumn("facility_exists", F.coalesce("facility_exists", F.lit(False)))


def ownership_route() -> Column:
    """The ownership path without its percentages, so a changed share is a new version of the same link."""
    return F.trim(F.regexp_replace("ownership_path", r"\s*\[[^\]]*\]", ""))


def ownership_link(rows: DataFrame) -> DataFrame:
    """Shape the current ownership table, or its change feed, for the history."""
    return rows.withColumn("ownership_route", ownership_route()).drop("_row_hash", "_updated_at", "facility_exists")


def ownership_rules() -> list[Rule]:
    return [
        Rule("source_id_present", F.col("source_id").isNotNull()),
        Rule("facility_exists", F.col("facility_exists")),
        Rule("share_in_range", F.col("share_pct").isNull() | F.col("share_pct").between(0, 100.5)),
        Rule("share_known", F.col("share_pct").isNotNull(), "warn"),
        Rule("owner_has_identifier", F.col("owner_lei").isNotNull() | F.col("owner_permid").isNotNull(), "warn"),
    ]


def country_emissions_annual(bronze: DataFrame) -> DataFrame:
    typed = bronze.where("gas = 'co2e_100yr' AND temporal_granularity = 'annual'").select(
        F.upper("iso3_country").alias("iso3_country"), "sector", "subsector",
        F.expr("try_cast(substring(start_time, 1, 4) as int)").alias("year"),
        number("emissions_quantity").alias("emissions_tco2e"),
        release_from_file().alias("ct_release"), "_batch_id", "_source_file", "_ingested_at",
    )
    return latest_per_key(typed, ["iso3_country", "subsector", "year"], ["_ingested_at"])


def country_rules() -> list[Rule]:
    # Forests remove carbon, so negative totals are expected here and are not an error
    return [
        Rule("key_present", F.col("iso3_country").isNotNull() & F.col("subsector").isNotNull() & F.col("year").isNotNull()),
        Rule("emissions_present", F.col("emissions_tco2e").isNotNull(), "warn"),
    ]


# ---------- Research database ----------

# These columns say what happened to a row and when. cdc.py turns them into a current table and a history.
CDC = ["_cdc_operation", "_cdc_lsn", "_cdc_seqval", "_cdc_commit_at", "_batch_id", "_source_file", "_ingested_at"]

COMPANY_KEYS = ["company_id"]
HOLDING_KEYS = ["portfolio_code", "company_id", "as_of_date"]
OVERRIDE_KEYS = ["override_id"]

# A new version of a company starts when one of these changes. An edit that only touches updated_at does not count.
COMPANY_TRACKED = [
    "cik", "prior_cik", "ticker", "company_name", "lei", "permid", "isin", "sic",
    "sector", "legal_country", "ct_entity_id", "match_method", "is_active",
]


def company(bronze: DataFrame) -> DataFrame:
    return bronze.select(
        "company_id", F.lpad("cik", 10, "0").alias("cik"), F.lpad("prior_cik", 10, "0").alias("prior_cik"), F.upper(F.trim("ticker")).alias("ticker"),
        clean_text("company_name").alias("company_name"), F.upper(F.trim("lei")).alias("lei"),
        clean_text("permid").alias("permid"), clean_text("isin").alias("isin"), clean_text("sic").alias("sic"),
        clean_text("sector").alias("sector"), clean_text("legal_country").alias("legal_country"),
        clean_text("ct_entity_id").alias("ct_entity_id"), "match_method", "is_active",
        F.col("updated_at").alias("source_updated_at"), *CDC,
    )


def company_rules() -> list[Rule]:
    return [
        Rule("cik_is_ten_digits", F.col("cik").rlike("^[0-9]{10}$")),
        Rule("ticker_present", F.col("ticker").isNotNull()),
        Rule("lei_is_valid", F.col("lei").isNull() | F.col("lei").rlike(LEI_PATTERN)),
        Rule("lei_present", F.col("lei").isNotNull(), "warn"),
        Rule("sector_present", F.col("sector").isNotNull()),
    ]


def portfolio_holding(bronze: DataFrame) -> DataFrame:
    return bronze.select(
        "portfolio_code", "company_id", "as_of_date", F.col("weight_pct").cast("double").alias("weight_pct"), *CDC,
    )


def holding_rules() -> list[Rule]:
    return [Rule("weight_in_range", (F.col("weight_pct") > 0) & (F.col("weight_pct") <= 100))]


def analyst_override(bronze: DataFrame) -> DataFrame:
    return bronze.select(
        "override_id", clean_text("owner_entity_id").alias("owner_entity_id"), clean_text("owner_name").alias("owner_name"),
        "decision", "company_id", clean_text("reason").alias("reason"), clean_text("reviewed_by").alias("reviewed_by"),
        F.col("updated_at").alias("source_updated_at"), *CDC,
    )


def override_rules() -> list[Rule]:
    return [
        Rule("owner_present", F.col("owner_entity_id").isNotNull()),
        Rule("decision_is_known", F.col("decision").isin("match", "no_match")),
        Rule("match_names_a_company", (F.col("decision") == "no_match") | F.col("company_id").isNotNull()),
    ]


# ---------- SEC ----------

FRAME = T.StructType([
    T.StructField("taxonomy", T.StringType()), T.StructField("tag", T.StringType()),
    T.StructField("ccp", T.StringType()), T.StructField("uom", T.StringType()),
    T.StructField("data", T.ArrayType(T.StructType([
        T.StructField("accn", T.StringType()), T.StructField("cik", T.LongType()),
        T.StructField("entityName", T.StringType()), T.StructField("start", T.StringType()),
        T.StructField("end", T.StringType()), T.StructField("val", T.DoubleType()),
    ]))),
])

# Companies tag revenue in different ways. The first tag that has a value wins.
REVENUE_TAGS = [
    "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax", "RegulatedAndUnregulatedOperatingRevenue",
]
OTHER_TAGS = {
    "NetIncomeLoss": "net_income_usd", "Assets": "total_assets_usd", "Liabilities": "total_liabilities_usd",
    "StockholdersEquity": "equity_usd", "PaymentsToAcquirePropertyPlantAndEquipment": "capex_usd",
}


def json_objects(bronze: DataFrame, schema: T.StructType) -> DataFrame:
    """ADF writes one JSON object per line, so I split the file and parse each line.

    ADF also starts each file with an invisible byte order mark. With the mark in place the
    first line parses to nulls without any error, so I remove it.
    """
    text = F.regexp_replace("value", "^\ufeff", "")
    lines = bronze.select(F.explode(F.split(text, r"\r?\n")).alias("line"), "_batch_id", "_source_file", "_ingested_at")
    return lines.where(F.length(F.trim("line")) > 1).withColumn("doc", F.from_json("line", schema)).drop("line")


def unparsed_lines(bronze: DataFrame, schema: T.StructType) -> int:
    """Number of JSON lines without a data block. Anything above zero means the source changed."""
    return json_objects(bronze, schema).where("doc.data IS NULL").count()


def company_fact(bronze: DataFrame) -> DataFrame:
    """Long table: one row per company, year and tag."""
    rows = json_objects(bronze, FRAME).select(
        F.col("doc.tag").alias("tag"), F.col("doc.uom").alias("unit"),
        F.regexp_extract("doc.ccp", r"^CY(\d{4})", 1).cast("int").alias("fiscal_year"),
        F.explode("doc.data").alias("d"), "_batch_id", "_source_file", "_ingested_at",
    ).select(
        F.lpad(F.col("d.cik").cast("string"), 10, "0").alias("cik"), "fiscal_year", "tag", "unit",
        F.col("d.val").alias("value"), F.to_date("d.start").alias("period_start"), F.to_date("d.end").alias("period_end"),
        F.col("d.accn").alias("accession_number"), F.col("d.entityName").alias("entity_name"),
        "_batch_id", "_source_file", "_ingested_at",
    )
    return latest_per_key(rows, ["cik", "fiscal_year", "tag"], ["_ingested_at", "period_end", "accession_number"])


def fact_rules() -> list[Rule]:
    return [
        Rule("key_present", F.col("cik").isNotNull() & F.col("fiscal_year").isNotNull() & F.col("tag").isNotNull()),
        Rule("unit_is_usd", F.col("unit") == "USD"),
        Rule("value_present", F.col("value").isNotNull()),
        Rule("revenue_not_negative", ~F.col("tag").isin(REVENUE_TAGS) | (F.col("value") >= 0), "warn"),
    ]


def company_financials_annual(facts: DataFrame) -> DataFrame:
    """Wide table: one row per company and year, with the revenue tag that was used."""
    def pick(tag: str) -> Column:
        return F.max(F.when(F.col("tag") == tag, F.col("value")))

    # Zero or negative revenue under one tag usually means the company reports under another one
    usable = [F.when(pick(tag) > 0, pick(tag)) for tag in REVENUE_TAGS]
    used = F.coalesce(*[F.when(pick(tag) > 0, F.lit(tag)) for tag in REVENUE_TAGS])
    wide = facts.groupBy("cik", "fiscal_year").agg(
        F.max("entity_name").alias("entity_name"), F.max("period_end").alias("period_end"),
        F.coalesce(*usable).alias("revenue_usd"), used.alias("revenue_tag"),
        *[pick(tag).alias(name) for tag, name in OTHER_TAGS.items()],
        F.lit("USD").alias("currency"),
        F.max("_batch_id").alias("_batch_id"), F.max("_ingested_at").alias("_ingested_at"),
    )
    from pyspark.sql import Window
    previous = F.lag("revenue_usd").over(Window.partitionBy("cik").orderBy("fiscal_year"))
    return wide.withColumn("revenue_change_ratio", F.col("revenue_usd") / previous)


def financials_rules() -> list[Rule]:
    ratio = F.col("revenue_change_ratio")
    return [
        Rule("key_present", F.col("cik").isNotNull() & F.col("fiscal_year").isNotNull()),
        Rule("revenue_below_one_trillion", F.col("revenue_usd").isNull() | (F.col("revenue_usd") < 1e12)),
        Rule("revenue_present", F.col("revenue_usd").isNotNull(), "warn"),
        Rule("revenue_change_plausible", ratio.isNull() | ratio.between(0.05, 20), "warn"),
    ]


TICKERS = T.StructType([
    T.StructField("fields", T.ArrayType(T.StringType())),
    T.StructField("data", T.ArrayType(T.ArrayType(T.StringType()))),
])


def sec_ticker(bronze: DataFrame) -> DataFrame:
    """Order of the SEC fields: cik, name, ticker, exchange."""
    rows = json_objects(bronze, TICKERS).select(F.explode("doc.data").alias("d"), "_batch_id", "_source_file", "_ingested_at")
    typed = rows.select(
        F.lpad(F.col("d")[0], 10, "0").alias("cik"), F.col("d")[1].alias("sec_name"),
        F.upper(F.col("d")[2]).alias("ticker"), F.col("d")[3].alias("exchange"),
        "_batch_id", "_source_file", "_ingested_at",
    )
    return latest_per_key(typed, ["ticker"], ["_ingested_at"])


def ticker_rules() -> list[Rule]:
    return [Rule("ticker_present", F.col("ticker").isNotNull()), Rule("cik_is_ten_digits", F.col("cik").rlike("^[0-9]{10}$"))]


# ---------- Identifiers ----------

ADDRESS = T.StructType([T.StructField("country", T.StringType()), T.StructField("city", T.StringType())])
LEI_DOC = T.StructType([T.StructField("data", T.ArrayType(T.StructType([
    T.StructField("id", T.StringType()),
    T.StructField("attributes", T.StructType([
        T.StructField("entity", T.StructType([
            T.StructField("legalName", T.StructType([T.StructField("name", T.StringType())])),
            T.StructField("legalAddress", ADDRESS), T.StructField("headquartersAddress", ADDRESS),
            T.StructField("jurisdiction", T.StringType()), T.StructField("category", T.StringType()),
            T.StructField("status", T.StringType()),
        ])),
        T.StructField("registration", T.StructType([
            T.StructField("status", T.StringType()), T.StructField("lastUpdateDate", T.StringType()),
        ])),
        T.StructField("permid", T.StringType()),
    ])),
])))])


def lei_entity(bronze: DataFrame) -> DataFrame:
    rows = json_objects(bronze, LEI_DOC).select(F.explode("doc.data").alias("d"), "_batch_id", "_source_file", "_ingested_at")
    entity, registration = "d.attributes.entity", "d.attributes.registration"
    typed = rows.select(
        F.col("d.id").alias("lei"), F.col(f"{entity}.legalName.name").alias("legal_name"),
        F.col(f"{entity}.legalAddress.country").alias("legal_country"),
        F.col(f"{entity}.headquartersAddress.country").alias("hq_country"),
        F.col(f"{entity}.jurisdiction").alias("jurisdiction"), F.col(f"{entity}.status").alias("entity_status"),
        F.col(f"{registration}.status").alias("registration_status"), F.col("d.attributes.permid").alias("permid"),
        F.to_timestamp(f"{registration}.lastUpdateDate").alias("gleif_updated_at"),
        "_batch_id", "_source_file", "_ingested_at",
    )
    return latest_per_key(typed, ["lei"], ["_ingested_at"])


def lei_rules() -> list[Rule]:
    return [
        Rule("lei_is_valid", F.col("lei").rlike(LEI_PATTERN)),
        Rule("legal_country_present", F.col("legal_country").isNotNull()),
        Rule("entity_is_active", F.col("entity_status") == "ACTIVE", "warn"),
    ]


CHILD_DOC = T.StructType([T.StructField("parent_lei", T.StringType()), *LEI_DOC.fields])


def lei_child(bronze: DataFrame) -> DataFrame:
    """One row per legal entity that a company consolidates. Each landed file is complete, so the newest one counts."""
    rows = json_objects(newest_batch(bronze), CHILD_DOC).select("doc.parent_lei", F.explode("doc.data").alias("d"), "_batch_id", "_source_file", "_ingested_at")
    entity = "d.attributes.entity"
    typed = rows.select(
        F.col("d.id").alias("lei"), "parent_lei", F.col(f"{entity}.legalName.name").alias("legal_name"),
        F.col(f"{entity}.legalAddress.country").alias("legal_country"), F.col(f"{entity}.status").alias("entity_status"),
        "_batch_id", "_source_file", "_ingested_at",
    )
    return latest_per_key(typed, ["lei", "parent_lei"], ["_ingested_at"])


def child_rules() -> list[Rule]:
    return [
        Rule("lei_is_valid", F.col("lei").rlike(LEI_PATTERN)),
        Rule("parent_lei_is_valid", F.col("parent_lei").rlike(LEI_PATTERN)),
        Rule("name_present", F.col("legal_name").isNotNull()),
        Rule("entity_is_active", F.col("entity_status") == "ACTIVE", "warn"),
    ]


FIGI = T.StructType([T.StructField("data", T.ArrayType(T.StructType([
    T.StructField(n, T.StringType()) for n in
    ("figi", "compositeFIGI", "shareClassFIGI", "ticker", "name", "exchCode", "securityType", "marketSector")
])))])


def security_identifier(bronze: DataFrame) -> DataFrame:
    """OpenFIGI answers in request order, and the answer already carries the ticker."""
    rows = json_objects(bronze, FIGI).select(F.explode("doc.data").alias("d"), "_batch_id", "_source_file", "_ingested_at")
    typed = rows.where("d.marketSector = 'Equity' AND d.exchCode = 'US'").select(
        F.upper(F.regexp_replace("d.ticker", "/", "-")).alias("ticker"), F.col("d.figi").alias("figi"),
        F.col("d.compositeFIGI").alias("composite_figi"), F.col("d.shareClassFIGI").alias("share_class_figi"),
        F.col("d.name").alias("security_name"), F.col("d.securityType").alias("security_type"),
        "_batch_id", "_source_file", "_ingested_at",
    )
    return latest_per_key(typed, ["ticker"], ["_ingested_at", "figi"])


def identifier_rules() -> list[Rule]:
    return [Rule("ticker_present", F.col("ticker").isNotNull()), Rule("figi_is_valid", F.col("figi").rlike("^BBG[A-Z0-9]{9}$"))]


# ---------- Prices ----------

def price_daily(bronze: DataFrame) -> DataFrame:
    typed = bronze.select(
        F.upper("ticker").alias("ticker"), F.to_date("trade_date").alias("trade_date"),
        *[F.col(c).cast("double").alias(c) for c in ("open", "high", "low", "close", "adj_close")],
        F.col("volume").cast("bigint").alias("volume"), "provider", F.lit("USD").alias("currency"),
        "_batch_id", "_source_file", "_ingested_at",
    )
    return latest_per_key(typed, ["ticker", "trade_date"], ["_ingested_at"])


def price_rules() -> list[Rule]:
    cent = 0.011  # Yahoo rounds, so high and low can miss the close by a cent
    return [
        Rule("key_present", F.col("ticker").isNotNull() & F.col("trade_date").isNotNull()),
        Rule("close_positive", (F.col("close") > 0) & (F.col("adj_close") > 0)),
        Rule("high_not_below_low", F.col("high") >= F.col("low") - cent),
        Rule("close_within_range", F.col("close").between(F.col("low") - cent, F.col("high") + cent), "warn"),
        Rule("volume_present", F.col("volume") > 0, "warn"),
    ]


# ---------- Reconciliation ----------

def facility_vs_country(emissions: DataFrame, country: DataFrame, tolerance_pct: float = 5.0) -> DataFrame:
    """Do the facilities add up to the official country total for the same subsector and year?"""
    ours = emissions.groupBy("subsector", F.year("month_start").alias("year")).agg(
        F.sum("emissions_tco2e").alias("facility_tco2e"), F.countDistinct("month_start").alias("months"))
    official = country.where("iso3_country = 'USA'").select("subsector", "year", F.col("emissions_tco2e").alias("country_tco2e"))
    joined = ours.where("months = 12").join(official, ["subsector", "year"])
    gap = 100 * (F.col("facility_tco2e") / F.col("country_tco2e") - 1)
    return joined.withColumn("gap_pct", gap).withColumn("within_tolerance", F.abs(gap) <= tolerance_pct)
