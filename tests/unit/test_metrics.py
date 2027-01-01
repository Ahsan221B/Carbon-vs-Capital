from datetime import date, timedelta
from math import log, sqrt
from statistics import stdev

import pytest
from pyspark.sql import functions as F

from carboncap import metrics as m

FACT = """facility_key bigint, company_id int, month_start date, owner_then_company_id int, is_listed boolean,
    emissions_reported_tco2e decimal(20,6), emissions_assumed_tco2e decimal(20,6), emissions_tco2e decimal(20,6)"""
COMPANY = "company_id int, company_key string, sector_key string, scope_fit string, is_listed boolean, is_current boolean"
MONEY = "company_id int, fiscal_year int, company_key string, revenue_usd double, revenue_tag string"


def months(plant, company, year, tonnes, then=None, assumed=0.0, count=12):
    return [(plant, company, date(year, i, 1), company if then is None else then, company > 0, tonnes - assumed, assumed, tonnes) for i in range(1, count + 1)]


@pytest.fixture(scope="module")
def carbon(spark):
    """Six power companies, one without revenue, one insurer and one oil producer."""
    rows = []
    for company in range(1, 7):
        rows += months(company, company, 2024, 100.0 * company) + months(company, company, 2025, 110.0 * company)
    rows += months(7, 7, 2025, 10.0) + months(8, 8, 2025, 10.0) + months(9, 9, 2025, 10.0)
    rows += months(20, 2, 2024, 50.0, then=0, assumed=50.0) + months(20, 2, 2025, 50.0, then=2, assumed=50.0)  # bought on 1 January 2025
    rows += months(30, 3, 2024, 40.0, then=1)  # company 1 sold it to company 3 at the end of 2024
    rows += months(30, 3, 2025, 40.0)
    rows += months(1, 1, 2026, 999.0, count=6) + months(40, 0, 2025, 5.0)
    fact = spark.createDataFrame(rows, FACT.replace("decimal(20,6)", "double")).select(
        *[F.col(c).cast("decimal(20,6)") if c.startswith("emissions") else F.col(c) for c in [p.split()[0] for p in FACT.replace("(20,6)", "").split(",")]])
    kinds = {7: ("other", "outside"), 8: ("power", "core"), 9: ("power", "partial"), 10: ("power", "core")}
    companies = spark.createDataFrame(
        [(i, f"k{i}", *kinds.get(i, ("power", "core")), True, True) for i in range(1, 11)] + [(0, "none", "not_applicable", "outside", False, True)], COMPANY)
    money = [(i, y, f"k{i}", 1e6 * 10, "Revenues") for i in (1, 2, 3, 4, 5, 6, 7, 9, 10) for y in (2024, 2025)] + [(8, 2025, "k8", None, None)]
    return {(r.company_id, r.year): r for r in m.company_carbon_annual(fact, spark.createDataFrame(money, MONEY), companies).collect()}


def test_only_full_years(carbon):
    assert {year for _, year in carbon} == {2024, 2025}
    assert all(company > 0 for company, _ in carbon)


def test_carbon_intensity_is_tonnes_per_million_dollars(carbon):
    assert carbon[(4, 2025)].carbon_intensity == pytest.approx(12 * 440 / 10)


def test_intensity_uses_the_owner_of_that_time(carbon):
    assert carbon[(2, 2024)].carbon_intensity == pytest.approx(12 * 200 / 10)  # not yet bought
    assert carbon[(2, 2025)].carbon_intensity == pytest.approx(12 * 270 / 10)
    assert carbon[(1, 2024)].carbon_intensity == pytest.approx(12 * 140 / 10)  # not yet sold
    assert carbon[(3, 2024)].carbon_intensity == pytest.approx(12 * 300 / 10)


def test_change_of_emissions_compares_the_same_plants(carbon):
    assert carbon[(2, 2025)].emissions_change == pytest.approx(270 / 250 - 1)
    assert carbon[(4, 2025)].emissions_change == pytest.approx(0.1)
    assert carbon[(4, 2024)].emissions_change is None


def test_reported_and_assumed(carbon):
    row = carbon[(2, 2025)]
    assert row.assumed_share == pytest.approx(50 / 270)
    assert row.carbon_intensity_reported == pytest.approx(12 * 220 / 10)
    assert row.emissions_tco2e == pytest.approx(row.emissions_reported_tco2e + row.emissions_assumed_tco2e)


def test_missing_intensity_has_a_reason(carbon):
    assert {c: carbon[(c, 2025)].intensity_status for c in (1, 7, 8, 9, 10)} == {1: "ok", 7: "outside_scope", 8: "no_revenue", 9: "ok", 10: "no_plants"}
    assert all(carbon[(c, 2025)].carbon_intensity is None for c in (7, 8, 10))


def test_percentile_ranks_core_companies_only(carbon):
    ranks = {c: carbon[(c, 2025)].sector_percentile for c in range(1, 11)}
    assert [ranks[c] for c in range(1, 7)] == pytest.approx([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    assert [ranks[c] for c in range(7, 11)] == [None] * 4
    assert carbon[(1, 2025)].sector_peers == 6 and carbon[(9, 2025)].sector_peers is None


def test_no_percentile_for_a_small_group(spark):
    fact = spark.createDataFrame([r for c in range(1, 5) for r in months(c, c, 2025, 1.0 * c)], FACT.replace("decimal(20,6)", "double"))
    companies = spark.createDataFrame([(i, f"k{i}", "cement", "core", True, True) for i in range(1, 5)], COMPANY)
    money = spark.createDataFrame([(i, 2025, f"k{i}", 1e6, "Revenues") for i in range(1, 5)], MONEY)
    rows = m.company_carbon_annual(fact, money, companies).collect()
    assert all(r.sector_percentile is None and r.sector_peers == 4 and r.carbon_intensity for r in rows)


def test_change_needs_the_year_right_before(spark):
    rows = spark.createDataFrame([(1, 2021, 10.0), (1, 2023, 20.0), (1, 2024, 30.0), (2, 2023, 0.0), (2, 2024, 5.0)], "company_id int, year int, v double")
    got = {(r.company_id, r.year): r.c for r in rows.withColumn("c", m.change("v")).collect()}
    assert got == {(1, 2021): None, (1, 2023): None, (1, 2024): 0.5, (2, 2023): None, (2, 2024): None}


def test_portfolio_is_a_weighted_average_of_what_is_covered(spark):
    day = date(2026, 12, 31)
    holdings = spark.createDataFrame([("P", 20261231, day, i, w) for i, w in [(1, 0.5), (2, 0.3), (3, 0.2)]] + [("Q", 20261231, day, 3, 1.0)],
                                     "portfolio_code string, date_key int, as_of_date date, company_id int, weight double")
    carbon = spark.createDataFrame([(1, 2025, 100.0, "core"), (2, 2025, 500.0, "partial"), (3, 2025, None, "outside")], "company_id int, year int, carbon_intensity double, scope_fit string")
    rows = {r.portfolio_code: r for r in m.portfolio_carbon(holdings, carbon).collect()}
    p = rows["P"]
    assert p.weighted_carbon_intensity == pytest.approx((0.5 * 100 + 0.3 * 500) / 0.8) and p.covered_weight_pct == pytest.approx(80)
    assert p.weighted_carbon_intensity_core == pytest.approx(100) and p.core_weight_pct == pytest.approx(50)
    assert (p.companies, p.companies_covered) == (3, 2)
    assert rows["Q"].weighted_carbon_intensity is None and rows["Q"].covered_weight_pct == 0


# ---------- Prices ----------

def weekdays(first, count):
    day, out = first, []
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day)
        day += timedelta(days=1)
    return out


def performance(spark, series):
    rows = [(1, int(d.strftime("%Y%m%d")), d, float(p)) for d, p in series]
    return {r.trade_date: r for r in m.price_performance(spark.createDataFrame(rows, "company_id int, date_key int, trade_date date, adj_close double")).collect()}


def test_return_and_volatility_against_a_calculation_by_hand(spark):
    days = weekdays(date(2024, 1, 1), 400)
    prices = [100 * (1.001 if i % 3 else 1.004) ** i for i in range(400)]
    series, last = dict(zip(days, prices)), days[-1]
    got = performance(spark, series.items())[last]
    for window in (30, 90, 365):
        start = max(d for d in days if d <= last - timedelta(days=window))
        logs = [log(series[b] / series[a]) for a, b in zip(days, days[1:]) if b > last - timedelta(days=window)]
        assert got[f"return_{window}d"] == pytest.approx(series[last] / series[start] - 1, abs=1e-7)
        assert got[f"volatility_{window}d"] == pytest.approx(stdev(logs) * sqrt(252), abs=1e-7)
        assert got[f"price_status_{window}d"] == "ok"


def test_young_share_has_no_long_window(spark):
    days = weekdays(date(2026, 1, 1), 70)
    got = performance(spark, [(d, 10 + i) for i, d in enumerate(days)])[days[-1]]
    assert (got.price_status_30d, got.price_status_90d, got.price_status_365d) == ("ok", "ok", "too_short")
    assert got.return_365d is None and got.volatility_365d is None


def test_broken_price_spoils_only_the_windows_that_hold_it(spark):
    days = weekdays(date(2024, 1, 1), 400)
    series = [(d, 10.0 + 0.01 * i) for i, d in enumerate(days)]
    series[-50] = (series[-50][0], 0.1)  # a price that falls to a hundredth and comes back
    got = performance(spark, series)[days[-1]]
    assert (got.price_status_30d, got.price_status_90d, got.price_status_365d) == ("ok", "broken_prices", "broken_prices")
    assert got.return_30d is not None and got.return_90d is None and got.volatility_365d is None


def test_hole_left_by_quarantine_is_noticed(spark):
    days = weekdays(date(2025, 1, 1), 200)
    series = [(d, 10.0 + 0.01 * i) for i, d in enumerate(days) if not 120 < i < 170]
    got = performance(spark, series)[days[-1]]
    assert got.price_status_30d == "ok" and got.price_status_90d == "broken_prices"
