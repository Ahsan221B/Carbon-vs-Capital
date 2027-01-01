import csv
from pathlib import Path

from carboncap.scope import CORE, CORE_SIC, EXCEPTIONS, OUTSIDE, PARTIAL, PARTIAL_SIC, scope_fit

ROOT = Path(__file__).parents[2]


def universe():
    with open(ROOT / "sql/seed/company_universe.csv", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def test_companies_with_another_main_business_are_outside():
    fits = {c["ticker"]: scope_fit(c["ticker"], c["sector"], c["sic"])[0] for c in universe()}
    assert {fits[t] for t in ("BRK-B", "AAPL", "PG", "GE", "DAL")} == {OUTSIDE}
    assert {fits[t] for t in ("DUK", "VST", "NUE", "CLF", "MPC", "PARR", "BTU", "EXP")} == {CORE}
    assert {fits[t] for t in ("XOM", "CVX", "COP", "DOW", "FCX", "UGI", "CODQL")} == {PARTIAL}


def test_every_company_of_the_universe_has_a_known_kind_of_business():
    for c in universe():
        known = c["sector"] in ("other", "chemicals") or c["ticker"] in EXCEPTIONS or c["sic"] in CORE_SIC or c["sic"] in PARTIAL_SIC
        assert known, f"{c['ticker']} with SIC {c['sic']} needs a decision in scope.py"


def test_an_unknown_business_does_not_get_into_the_ranking():
    assert scope_fit("NEW", "metals_and_mining", "9999")[0] == PARTIAL
    assert scope_fit("NEW", "metals_and_mining", None)[0] == PARTIAL
