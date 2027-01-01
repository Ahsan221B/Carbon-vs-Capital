import csv
import subprocess
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from pyspark.sql import functions as F

from carboncap import gold as g

END = datetime(9999, 12, 31)
HISTORY = """company_id int, ticker string, company_name string, cik string, prior_cik string, lei string, isin string, sic string, sector string,
    legal_country string, is_active boolean, valid_from timestamp, valid_to timestamp, is_current boolean, valid_from_lsn string, version_key string"""


def version(company_id, ticker, start, end=END, name="Name", cik="0000000001", prior=None, sector="power_and_utilities", sic="4911", country="US"):
    return (company_id, ticker, name, cik, prior, None, None, sic, sector, country, True, start, end, end == END, start.isoformat(), f"{company_id}-{start.isoformat()}-version")


@pytest.fixture(scope="module")
def companies(spark):
    """Duke changed its name twice on one day. Exxon has a number from before. ZZTEST is made up."""
    first, noon, evening = datetime(2027, 1, 1, 6), datetime(2027, 3, 10, 12), datetime(2027, 3, 10, 20)
    rows = [
        version(1, "DUK", first, noon, "Duke Old"), version(1, "DUK", noon, evening, "Duke Typo"), version(1, "DUK", evening, END, "Duke New"),
        version(2, "XOM", first, cik="0000000022", prior="0000000002", sector="oil_and_gas", sic="2911"),
        version(3, "CEG", first, cik="0000000003"), version(116, "ZZTEST", first, noon),
    ]
    return g.dim_company(spark.createDataFrame(rows, HISTORY)).cache()


# ---------- Dimensions ----------

def test_company_keys_are_unique_and_the_test_company_is_gone(companies):
    assert g.broken_keys(companies, ["company_key"]) == []
    assert companies.where("company_id = 116").count() == 0
    assert all(len(r.company_key) == 16 for r in companies.where("is_listed").collect())


def test_first_version_reaches_back_and_keeps_its_real_start(companies):
    rows = companies.where("company_id = 1").orderBy("recorded_from").collect()
    assert rows[0].valid_from.year == 1900 and rows[0].recorded_from == datetime(2027, 1, 1, 6)
    assert rows[1].valid_from == rows[1].recorded_from
    assert [r.is_current for r in rows] == [False, False, True]


def test_company_has_a_scope_fit_and_a_country(companies):
    row = companies.where("company_id = 2").first()
    assert (row.scope_fit, row.country_key) == ("partial", "USA") and row.scope_reason


def test_dates_are_complete(spark):
    dates = g.dim_date(spark)
    assert g.broken_keys(dates, ["date_key"]) == []
    row = dates.where("date_key = 20240229").first()
    assert (row.date, row.year, row.quarter, row.month_name, row.is_month_end, row.weekday_name) == (date(2024, 2, 29), 2024, 1, "February", True, "Thursday")
    assert dates.count() == 4383


@pytest.mark.parametrize("day, expected", [
    (date(2021, 6, 30), "Duke Old"), (date(2027, 3, 9), "Duke Old"),
    (date(2027, 3, 10), "Duke New"),  # three versions on one day, and the last one counts
    (date(2027, 3, 11), "Duke New"),
])
def test_fact_gets_the_version_of_its_day(spark, companies, day, expected):
    facts = spark.createDataFrame([(1, day)], "company_id int, day date")
    rows = g.with_version(facts, companies, F.col("day")).join(companies.select("company_key", "company_name"), "company_key").collect()
    assert [r.company_name for r in rows] == [expected]


def test_company_that_left_gets_no_facts_afterwards(spark):
    gone = g.dim_company(spark.createDataFrame([version(5, "OLD", datetime(2027, 1, 1), datetime(2027, 2, 1, 9))], HISTORY))
    facts = spark.createDataFrame([(5, date(2027, 1, 31)), (5, date(2027, 2, 1)), (5, date(2027, 5, 1))], "company_id int, day date")
    assert [r.day for r in g.with_version(facts, gone, F.col("day")).collect()] == [date(2027, 1, 31)]


# ---------- Emissions ----------

@pytest.fixture(scope="module")
def star(spark, companies):
    """Plant 1 is shared, 2 belongs to CEG and was bought, 3 has other owners, 4 has none, 5 is a region."""
    months = [date(2022, 9, 1), date(2022, 10, 1), date(2022, 11, 1)]
    subsector = {1: "electricity-generation", 2: "electricity-generation", 3: "cement", 4: "cement", 5: "oil-and-gas-production", 6: "cement"}
    emissions = spark.createDataFrame(
        [(s, m, subsector[s], 100.0 / 3 * s, "5.10.0") for s in subsector for m in months],
        "source_id bigint, month_start date, subsector string, emissions_tco2e double, ct_release string")
    shares = spark.createDataFrame(
        [(1, 1, 0.5, 0.0), (1, 2, 0.0, 0.333333), (2, 3, 1.0, 0.0), (6, 2, 0.25, 0.0)], "source_id bigint, company_id int, share_reported double, share_assumed double")
    owners = spark.createDataFrame([(1, "A -> P [50%]"), (2, "CEG -> Calpine LLC [unknown %] -> P2 [100%]"), (3, "Somebody -> P3"), (6, "XOM -> P6")], "source_id bigint, ownership_path string")
    people = spark.createDataFrame([(1, "DUK"), (2, "XOM"), (3, "CEG")], "company_id int, ticker string")
    listed = spark.createDataFrame([
        ("calpine", "CEG", None, "A fund", "2022-10-20", "2022-11-01", None, "Calpine", "", "url"),
        ("swap", "XOM", "DUK", "Duke", "2022-10-01", "2022-10-01", "6 99", None, "", "url"),
    ], "deal_id string, buyer_ticker string, seller_ticker string, seller_name string, closed_on string, first_month string, source_ids string, path_contains string, note string, source_url string")
    deals = g.ownership_deal(listed, shares, owners, people)
    fact = g.fact_emissions_monthly(emissions, shares, owners, companies, deals).cache()
    return {"emissions": emissions, "shares": shares, "owners": owners, "people": people, "listed": listed, "deals": deals, "fact": fact}


def test_every_plant_and_month_adds_up_to_silver(star):
    silver = {(r.source_id, r.month_start): r.emissions_tco2e for r in star["emissions"].collect()}
    gold = {(r.facility_key, r.month_start): r.t for r in star["fact"].groupBy("facility_key", "month_start").agg(F.sum("emissions_tco2e").alias("t")).collect()}
    assert gold.keys() == silver.keys()
    assert all(abs(float(gold[k]) - silver[k]) < 1e-5 for k in silver)
    shares = star["fact"].groupBy("facility_key", "month_start").agg(F.sum(F.expr("share_reported + share_assumed + share_unattributed")).alias("s")).collect()
    assert all(abs(r.s - 1) < 1e-5 for r in shares)


def test_emissions_key_is_unique_and_leads_to_a_company(star, companies):
    parents = {"company_key": (companies, "company_key"), "owner_then_company_key": (companies, "company_key")}
    assert g.broken_keys(star["fact"], ["facility_key", "company_id", "date_key"], parents) == []


def test_reported_and_assumed_stay_apart(star):
    rows = {r.company_id: r for r in star["fact"].where("facility_key = 1 AND date_key = 20220901").collect()}
    assert rows[1].emissions_reported_tco2e == Decimal("16.666667") and rows[1].emissions_assumed_tco2e == 0
    assert rows[2].emissions_reported_tco2e == 0 and rows[2].emissions_assumed_tco2e == Decimal("11.111100")
    assert rows[0].emissions_unattributed_tco2e == Decimal("5.555566") and not rows[0].is_listed


def test_plants_without_a_listed_owner_stay_visible(star):
    owner = {r.facility_key: r.company_id for r in star["fact"].where("date_key = 20220901 AND facility_key IN (3, 4, 5)").collect()}
    assert owner == {3: g.NO_LISTED_OWNER, 4: g.OWNER_UNKNOWN, 5: g.OWNER_UNKNOWN}
    assert star["fact"].where("facility_key = 2 AND NOT is_listed").count() == 0  # a plant with one full owner has no rest


def test_bought_plant_counts_for_the_seller_before_the_deal(star):
    def owners(plant):
        return {r.date_key: (r.company_id, r.owner_then_company_id, r.is_before_deal) for r in star["fact"].where(f"facility_key = {plant} AND is_listed").collect()}

    assert owners(2) == {20220901: (3, 0, True), 20221001: (3, 0, True), 20221101: (3, 3, False)}
    assert owners(6) == {20220901: (2, 1, True), 20221001: (2, 2, False), 20221101: (2, 2, False)}


def test_both_owner_roles_add_up_to_the_same_total(star):
    def total(role):
        return star["fact"].groupBy(role).agg(F.sum("emissions_tco2e").alias("t")).agg(F.sum("t")).first()[0]

    assert total("company_id") == total("owner_then_company_id")


def test_deal_counts_only_for_plants_that_the_buyer_has(star):
    assert {(r.deal_id, r.facility_key, r.seller_company_id) for r in star["deals"].collect()} == {("calpine", 2, 0), ("swap", 6, 1)}


def test_same_input_gives_the_same_rows(star, companies):
    again = g.fact_emissions_monthly(star["emissions"].repartition(7), star["shares"], star["owners"], companies, star["deals"])
    assert again.exceptAll(star["fact"]).count() == 0 and star["fact"].exceptAll(again).count() == 0


def test_list_of_deals_is_well_formed():
    with open(Path(__file__).parents[2] / "databricks/seed/ownership_deals.csv", encoding="utf-8", newline="") as file:
        deals = list(csv.DictReader(file))
    assert len({d["deal_id"] for d in deals}) == len(deals)
    for d in deals:
        assert d["source_url"].startswith("https://") and d["buyer_ticker"] and bool(d["source_ids"]) != bool(d["path_contains"])
        first = date.fromisoformat(d["first_month"])
        assert first.day == 1
        if d["closed_on"]:
            closed = date.fromisoformat(d["closed_on"])
            months = (first.year - closed.year) * 12 + first.month - closed.month
            assert months == (0 if closed.day <= 15 else 1), f"{d['deal_id']} starts in the wrong month"


# ---------- Financials, prices, holdings ----------

FILED = "cik string, fiscal_year int, period_end date, revenue_usd double, revenue_tag string, net_income_usd double, total_assets_usd double, total_liabilities_usd double, equity_usd double, capex_usd double, currency string"


def filed(cik, year, revenue, assets=1.0):
    return (cik, year, date(year, 12, 31), revenue, "Revenues" if revenue else None, 1.0, assets, 1.0, 1.0, 1.0, "USD")


def test_revenue_falls_back_to_the_number_from_before(spark, companies):
    filings = spark.createDataFrame([
        filed("0000000002", 2024, 300.0), filed("0000000002", 2025, 332.0, 7.0), filed("0000000022", 2025, None, 9.0),
        filed("0000000022", 2026, 340.0), filed("0000000002", 2026, 1.0), filed("0000000001", 2025, 31.0), filed("0000009999", 2025, 5.0),
    ], FILED)
    fact = g.fact_company_financials_annual(filings, companies)
    assert g.broken_keys(fact, ["company_id", "fiscal_year"]) == []
    got = {(r.company_id, r.fiscal_year): (r.revenue_usd, r.source_cik, r.is_from_prior_cik, r.total_assets_usd) for r in fact.collect()}
    assert got[(2, 2025)] == (332.0, "0000000002", True, 7.0)  # assets and revenue come from the same filer
    assert got[(2, 2026)][:3] == (340.0, "0000000022", False)
    assert set(got) == {(1, 2025), (2, 2024), (2, 2025), (2, 2026)}


PRICE = "ticker string, trade_date date, open double, high double, low double, close double, adj_close double, volume bigint, currency string"


def test_prices_survive_a_new_ticker(spark):
    change = datetime(2027, 2, 1, 15)
    renamed = g.dim_company(spark.createDataFrame([version(4, "OLD", datetime(2027, 1, 1), change), version(4, "NEW", change)], HISTORY))
    days = [("OLD", date(2027, 1, 29), 1.0), ("NEW", date(2027, 1, 29), 1.1), ("OLD", date(2027, 2, 1), 2.0), ("NEW", date(2027, 2, 1), 2.1), ("NEW", date(2027, 2, 2), 3.0), ("XYZ", date(2027, 2, 2), 9.0)]
    fact = g.fact_price_daily(spark.createDataFrame([(t, d, p, p, p, p, p, 1, "USD") for t, d, p in days], PRICE), renamed)
    assert g.broken_keys(fact, ["company_id", "date_key"]) == []
    assert {(r.date_key, r.ticker, r.adj_close) for r in fact.collect()} == {(20270129, "OLD", 1.0), (20270201, "NEW", 2.1), (20270202, "NEW", 3.0)}


def test_portfolio_weights_add_up_to_one(spark, companies):
    holdings = spark.createDataFrame([("P", i, date(2026, 12, 31), 33.333333) for i in (1, 2, 3)], "portfolio_code string, company_id int, as_of_date date, weight_pct double")
    fact = g.fact_portfolio_holdings(holdings, companies)
    assert abs(sum(r.weight for r in fact.collect()) - 1) < 1e-9
    assert g.broken_keys(fact, ["portfolio_code", "company_id", "date_key"], {"company_key": (companies, "company_key")}) == []


# ---------- Checks ----------

def test_reconcile_finds_a_missing_plant(spark, companies, star):
    from carboncap.resolution import coverage
    empty = {
        "company_financials_annual": spark.createDataFrame([filed("0000000001", 2025, 31.0)], FILED),
        "price_daily": spark.createDataFrame([("DUK", date(2026, 1, 2), 1.0, 1.0, 1.0, 1.0, 1.0, 1, "USD")], PRICE),
        "portfolio_holding": spark.createDataFrame([("P", 1, date(2026, 12, 31), 100.0)], "portfolio_code string, company_id int, as_of_date date, weight_pct double"),
    }
    shares = star["shares"].withColumn("share_total", F.expr("share_reported + share_assumed"))
    silver = {**empty, "emissions_monthly": star["emissions"], "attribution_coverage": coverage(star["emissions"], shares)}
    gold = {
        "dim_company": companies, "fact_emissions_monthly": star["fact"], "fact_company_financials_annual": g.fact_company_financials_annual(empty["company_financials_annual"], companies),
        "fact_price_daily": g.fact_price_daily(empty["price_daily"], companies), "fact_portfolio_holdings": g.fact_portfolio_holdings(empty["portfolio_holding"], companies),
    }
    good = g.reconcile(spark, silver.get, gold.get)
    assert good.where("NOT passed").count() == 0 and good.select("check_name").distinct().count() == 8
    gold["fact_emissions_monthly"] = star["fact"].where("facility_key <> 4")
    failed = {r.check_name for r in g.reconcile(spark, silver.get, gold.get).where("NOT passed").collect()}
    assert failed == {"emissions_total", "plants_and_months"}


def test_broken_keys_are_named(spark):
    table = spark.createDataFrame([(1, "a"), (1, "b"), (None, "c")], "id int, parent string")
    parents = {"parent": (spark.createDataFrame([("a",), ("b",)], "key string"), "key")}
    assert g.broken_keys(table, ["id"], parents) == ["empty key in ['id']", "['id'] is not unique", "parent without a match in its dimension"]


def test_gold_runs_without_the_matching_library():
    """The gold task has no rapidfuzz in its environment, so nothing here may import it on the way."""
    code = "import sys; sys.modules['rapidfuzz'] = None; import carboncap.gold, carboncap.metrics, carboncap.incremental"
    source = Path(__file__).parents[2] / "databricks/src"
    subprocess.run([sys.executable, "-c", code], check=True, cwd=source)
