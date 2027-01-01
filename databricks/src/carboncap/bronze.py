"""Bronze: raw files into append only Delta tables with Auto Loader (FR7, FR8)."""

from __future__ import annotations

from dataclasses import dataclass, field

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from .config import CHECKPOINTS, LANDING, table


@dataclass(frozen=True)
class BronzeSource:
    target: str
    folder: str
    file_format: str
    options: dict = field(default_factory=dict)


# CSV columns stay text. JSON responses stay as one raw string per response, so a change in an
# API can never break bronze. All casting and parsing happens in silver.
CSV = {"header": "true", "quote": '"', "escape": '"', "cloudFiles.inferColumnTypes": "false"}
SOURCES = [
    BronzeSource("climate_trace_emissions", "climate_trace_unpacked/emissions_sources", "csv", CSV),
    BronzeSource("climate_trace_ownership", "climate_trace_unpacked/emissions_sources_ownership", "csv", CSV),
    BronzeSource("climate_trace_country_emissions", "climate_trace_unpacked/country_emissions", "csv", CSV),
    BronzeSource("sec_company_tickers", "sec_company_tickers", "text"),
    BronzeSource("sec_frames", "sec_frames", "text"),
    BronzeSource("gleif_lei_records", "gleif_lei_records", "text"),
    BronzeSource("gleif_children", "gleif_children", "text"),
    BronzeSource("openfigi_mapping", "openfigi_mapping", "text"),
    BronzeSource("price_daily", "prices", "parquet"),
    # The first file of each is a full copy, every later file holds only changes (ADR 0016)
    BronzeSource("research_company_universe_changes", "research_company_universe_changes", "parquet"),
    BronzeSource("research_portfolio_holdings_changes", "research_portfolio_holdings_changes", "parquet"),
    BronzeSource("research_analyst_overrides_changes", "research_analyst_overrides_changes", "parquet"),
]


def add_metadata(df: DataFrame) -> DataFrame:
    return (
        df.withColumn("_source_file", F.col("_metadata.file_path"))
        .withColumn("_batch_id", F.regexp_extract(F.col("_metadata.file_path"), r"run_id(?:=|%3D)([^/]+)", 1))
        .withColumn("_ingested_at", F.current_timestamp())
    )


def load(spark: SparkSession, source: BronzeSource) -> int:
    """Pick up only the files that arrived since the last run. Returns the number of new rows."""
    target = table("bronze", source.target)
    checkpoint = f"{CHECKPOINTS}/{source.target}"
    before = spark.table(target).count() if spark.catalog.tableExists(target) else 0
    reader = (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", source.file_format)
        .option("cloudFiles.schemaLocation", checkpoint)
        .option("cloudFiles.partitionColumns", "ingest_date")
    )
    if source.file_format == "text":
        reader = reader.option("wholetext", "true")
    else:
        reader = reader.option("cloudFiles.schemaEvolutionMode", "addNewColumns")
    for key, value in source.options.items():
        reader = reader.option(key, value)

    query = (
        add_metadata(reader.load(f"{LANDING}/{source.folder}"))
        .writeStream.option("checkpointLocation", checkpoint)
        .option("mergeSchema", "true").trigger(availableNow=True).toTable(target)
    )
    query.awaitTermination()
    # Serverless does not report progress numbers for these streams, so I count the table instead
    return spark.table(target).count() - before


def load_with_schema_retry(spark: SparkSession, source: BronzeSource, attempts: int = 3) -> int:
    """Auto Loader stops once when it meets a new column, stores it, and works on the next try."""
    for attempt in range(1, attempts + 1):
        try:
            return load(spark, source)
        except Exception as error:
            if "UNKNOWN_FIELD_EXCEPTION" not in str(error) or attempt == attempts:
                raise
    return 0
