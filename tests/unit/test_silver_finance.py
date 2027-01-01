import json

from carboncap import silver as s
from carboncap.quality import check, split, summarise


def text(spark, *docs, batch="b1", ingested="2026-01-01"):
    return spark.createDataFrame([("\n".join(json.dumps(d) for d in docs), batch, "/x.json", ingested)],
                                 "value string, _batch_id string, _source_file string, _ingested_at string")


def frame(tag, year, *values, unit="USD"):
    return {"taxonomy": "us-gaap", "tag": tag, "ccp": f"CY{year}", "uom": unit,
            "data": [{"accn": "a", "cik": c, "entityName": f"Co {c}", "start": f"{year}-01-01", "end": f"{year}-12-31", "val": v} for c, v in values]}


def test_frames_become_one_row_per_company_year_and_tag(spark):
    rows = s.company_fact(text(spark, frame("Revenues", 2023, (320193, 5.0)), frame("Revenues", 2024, (320193, 6.0)))).collect()
    assert {(r.cik, r.fiscal_year, r.value) for r in rows} == {("0000320193", 2023, 5.0), ("0000320193", 2024, 6.0)}


def test_byte_order_mark_does_not_lose_the_first_year(spark):
    docs = [frame("Revenues", 2020, (1, 5.0)), frame("Revenues", 2021, (1, 6.0))]
    value = "\ufeff" + "\r\n".join(json.dumps(d) for d in docs)
    bronze = spark.createDataFrame([(value, "b", "/x", "2026")], "value string, _batch_id string, _source_file string, _ingested_at string")
    assert sorted(r.fiscal_year for r in s.company_fact(bronze).collect()) == [2020, 2021]
    assert s.unparsed_lines(bronze, s.FRAME) == 0


def test_a_response_without_data_is_counted_as_broken(spark):
    assert s.unparsed_lines(text(spark, {"error": "try later"}), s.FRAME) == 1


def test_instant_periods_are_read_as_their_year(spark):
    doc = frame("Assets", 2024, (1, 9.0)) | {"ccp": "CY2024Q4I"}
    assert s.company_fact(text(spark, doc)).first().fiscal_year == 2024


def test_first_revenue_tag_with_a_positive_value_wins(spark):
    facts = s.company_fact(text(spark, frame("Revenues", 2024, (1, 0.0), (2, 7.0)), frame("RevenueFromContractWithCustomerExcludingAssessedTax", 2024, (1, 50.0), (2, 99.0))))
    out = {r.cik[-1]: (r.revenue_usd, r.revenue_tag) for r in s.company_financials_annual(facts).collect()}
    assert out == {"1": (50.0, "RevenueFromContractWithCustomerExcludingAssessedTax"), "2": (7.0, "Revenues")}


def test_implausible_revenue_jump_is_flagged_but_kept(spark):
    facts = s.company_fact(text(spark, frame("Revenues", 2023, (1, 1.0)), frame("Revenues", 2024, (1, 1000.0))))
    good, bad = split(check(s.company_financials_annual(facts), s.financials_rules()))
    assert bad.count() == 0
    assert good.where("fiscal_year = 2024").first()._dq_warnings == ["revenue_change_plausible"]


def test_facts_in_another_currency_are_quarantined(spark):
    _, bad = split(check(s.company_fact(text(spark, frame("Revenues", 2024, (1, 1.0), unit="EUR"))), s.fact_rules()))
    assert bad.first()._dq_errors == ["unit_is_usd"]


def test_sec_ticker_list(spark):
    doc = {"fields": ["cik", "name", "ticker", "exchange"], "data": [[320193, "Apple Inc.", "aapl", "Nasdaq"], [1, "No exchange", "XX", None]]}
    rows = {r.ticker: (r.cik, r.exchange) for r in s.sec_ticker(text(spark, doc)).collect()}
    assert rows == {"AAPL": ("0000320193", "Nasdaq"), "XX": ("0000000001", None)}


def test_openfigi_keeps_us_equity_and_normalises_share_classes(spark):
    base = {"figi": "BBG000B9XRY4", "ticker": "BRK/B", "name": "X", "exchCode": "US", "securityType": "Common Stock", "marketSector": "Equity"}
    docs = [{"data": [base, base | {"exchCode": "LN", "ticker": "ZZ"}]}, {"warning": "No identifier found."}]
    assert [r.ticker for r in s.security_identifier(text(spark, *docs)).collect()] == ["BRK-B"]


def test_company_columns_are_cleaned_and_padded(spark):
    cols = ("company_id int, cik string, prior_cik string, ticker string, company_name string, lei string, permid string, isin string, sic string, "
            "sector string, legal_country string, ct_entity_id string, match_method string, is_active boolean, updated_at string, _cdc_operation string, "
            "_cdc_lsn string, _cdc_seqval string, _cdc_commit_at string, _batch_id string, _source_file string, _ingested_at string")
    raw = (1, "123", None, " duk ", "Duke  Energy", None, None, None, "4911", "power_and_utilities", "US", "E1", "exact_name", True, "2026-01-01",
           "snapshot", "0x01", None, "2026-01-01", "b1", "/f", "2026-01-01")
    out = s.company(spark.createDataFrame([raw], cols)).first()
    assert (out.cik, out.ticker, out.company_name) == ("0000000123", "DUK", "Duke Energy")


def test_an_override_that_matches_must_name_a_company(spark):
    cols = ("override_id int, owner_entity_id string, owner_name string, decision string, company_id int, reason string, reviewed_by string, updated_at string, "
            "_cdc_operation string, _cdc_lsn string, _cdc_seqval string, _cdc_commit_at string, _batch_id string, _source_file string, _ingested_at string")
    meta = ("insert", "0x01", "0x01", "2027-01-01", "b1", "/f", "2027-01-01")
    rows = [(1, "E1", "Con Ed", "match", 5, None, "me", "2027-01-01", *meta), (2, "E2", "Unknown LLC", "match", None, None, "me", "2027-01-01", *meta),
            (3, "E3", "City of X", "no_match", None, "A city", "me", "2027-01-01", *meta)]
    good, bad = split(check(s.analyst_override(spark.createDataFrame(rows, cols)), s.override_rules()))
    assert sorted(r.override_id for r in good.collect()) == [1, 3]
    assert bad.first()._dq_errors == ["match_names_a_company"]


def test_impossible_prices_are_quarantined(spark):
    cols = "ticker string, trade_date string, open double, high double, low double, close double, adj_close double, volume bigint, provider string, _batch_id string, _source_file string, _ingested_at string"
    row = lambda t, high, low, close: (t, "2024-01-02", close, high, low, close, close, 10, "yfinance", "b", "/x", "2026")
    good, bad = split(check(s.price_daily(spark.createDataFrame([row("A", 11.0, 9.0, 10.0), row("B", 11.0, 9.0, -1.0), row("C", 5.0, 9.0, 7.0)], cols)), s.price_rules()))
    assert [r.ticker for r in good.collect()] == ["A"]
    assert {r.ticker for r in bad.collect()} == {"B", "C"}


def test_an_empty_table_has_zero_failures_and_not_null(spark):
    empty = spark.createDataFrame([], "weight_pct double")
    assert summarise(check(empty, s.holding_rules()), s.holding_rules(), "portfolio_holding").first().rows_failed == 0
