import os
import sys
from pathlib import Path

import pytest
from delta import configure_spark_with_delta_pip
from pyspark.sql import SparkSession

sys.path.insert(0, str(Path(__file__).parents[1] / "databricks" / "src"))

# The merge tests need the Delta library, which Spark downloads from Maven on the first run.
# Set SKIP_DELTA_TESTS=1 to run everything else on a machine without that access.
WITH_DELTA = os.environ.get("SKIP_DELTA_TESTS") != "1"


@pytest.fixture(scope="session")
def spark(tmp_path_factory):
    builder = (
        SparkSession.builder.master("local[2]").appName("carboncap-tests")
        .config("spark.sql.shuffle.partitions", "2").config("spark.ui.enabled", "false")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.warehouse.dir", str(tmp_path_factory.mktemp("warehouse")))
    )
    if WITH_DELTA:
        builder = configure_spark_with_delta_pip(
            builder.config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
            .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        )
    session = builder.getOrCreate()
    yield session
    session.stop()


@pytest.fixture
def delta_table(spark):
    """A table name that is free before the test and gone after it."""
    if not WITH_DELTA:
        pytest.skip("SKIP_DELTA_TESTS is set")
    spark.sql("DROP TABLE IF EXISTS merge_test")
    yield "merge_test"
    spark.sql("DROP TABLE IF EXISTS merge_test")
