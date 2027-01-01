from decimal import Decimal

import pytest

from carboncap import snowflake as sf


def test_unknown_types_are_an_error():
    assert sf.column_type("decimal(20,6)") == "NUMBER(20,6)"
    assert sf.column_type("bigint") == "NUMBER(19,0)"
    with pytest.raises(ValueError):
        sf.column_type("array<string>")


def test_create_marks_the_key_and_keeps_staging_transient():
    columns = [("sector_key", "string"), ("sort_order", "int")]
    marts = sf.create_sql(sf.MARTS, "dim_sector", columns, ["sector_key"])
    assert "SECTOR_KEY VARCHAR NOT NULL" in marts and "SORT_ORDER NUMBER(10,0)," in marts
    assert "PRIMARY KEY (SECTOR_KEY)" in marts and "TRANSIENT" not in marts
    assert "TRANSIENT TABLE" in sf.create_sql(sf.STAGING, "dim_sector", columns, ["sector_key"])
    with pytest.raises(ValueError):
        sf.create_sql(sf.MARTS, "dim_sector", columns, ["company_id"])


def test_merge_skips_equal_rows_and_never_updates_a_key():
    sql = sf.merge_sql("fact_price_daily", ["company_id", "date_key", "close", "_row_hash"], ["company_id", "date_key"])
    assert "ON t.COMPANY_ID = s.COMPANY_ID AND t.DATE_KEY = s.DATE_KEY" in sql
    assert "WHEN MATCHED AND t._ROW_HASH <> s._ROW_HASH" in sql
    assert "UPDATE SET CLOSE = s.CLOSE, _ROW_HASH = s._ROW_HASH\n" in sql


def test_deletes_and_merge_share_one_transaction():
    steps = sf.load_statements("dim_sector", ["sector_key", "_row_hash"], ["sector_key"], 7)
    assert [s.split()[0] for s in steps] == ["BEGIN", "DELETE", "MERGE", "COMMIT"]


def test_empty_staging_never_empties_marts():
    with pytest.raises(ValueError):
        sf.load_statements("dim_sector", ["sector_key", "_row_hash"], ["sector_key"], 0)


def test_every_table_has_a_row_check():
    assert {c.table for c in sf.CHECKS if c.expression == "COUNT(*)"} == set(sf.TABLES)


def test_emissions_must_agree_exactly_and_prices_almost():
    emissions = next(c for c in sf.CHECKS if c.name == "emissions")
    prices = next(c for c in sf.CHECKS if c.name == "adjusted close")
    assert sf.agrees(emissions, Decimal("1.000001"), Decimal("1.000001"))
    assert not sf.agrees(emissions, Decimal("1.000001"), Decimal("1.000002"))
    assert sf.agrees(prices, 1000.0, 1000.0000000001) and not sf.agrees(prices, 1000.0, 1000.1)
    assert not sf.agrees(prices, 1000.0, None)


def test_key_loses_its_frame():
    assert sf.key_body("-----BEGIN PRIVATE KEY-----\nAAA\nBBB\n-----END PRIVATE KEY-----\n") == "AAABBB"
    with pytest.raises(ValueError):
        sf.key_body("-----BEGIN ENCRYPTED PRIVATE KEY-----\nAAA\n-----END ENCRYPTED PRIVATE KEY-----")
