"""The website shows site/data.json, so a bad file must not get online."""
import json
from pathlib import Path

SITE = Path(__file__).resolve().parents[2] / "site"
DATA = json.loads((SITE / "data.json").read_text())
PAGE = (SITE / "index.html").read_text()
YEARS = range(2021, 2026)


def intensity(sectors, year):
    """Average carbon intensity when every company has the same weight."""
    values = [c["y"][year - 2021][3] for c in DATA["companies"] if c["s"] in sectors and c["y"][year - 2021]]
    values = [v for v in values if v is not None]
    return sum(values) / len(values)


def test_portfolios_match_the_official_numbers():
    everything = {c["s"] for c in DATA["companies"]} - {"Other"}
    for year, portfolio, benchmark, *_ in DATA["comparison"]:
        assert abs(intensity({"Power and utilities"}, year) - portfolio) < 1
        assert abs(intensity(everything, year) - benchmark) < 1


def test_monthly_totals_are_complete():
    for year in YEARS:
        rows = [r for r in DATA["months"] if r[0].startswith(str(year))]
        assert len({r[0] for r in rows}) == 12
        assert 2.5e9 < sum(sum(r[2:]) for r in rows) < 4e9


def test_every_company_has_five_years_and_reported_plus_assumed_shares():
    assert len(DATA["companies"]) >= 100
    for company in DATA["companies"]:
        assert len(company["y"]) == len(YEARS)
        assert all((part or 0) >= 0 for year in company["y"] if year for part in year[:2])


def test_plants_point_to_known_groups_and_sit_on_the_map():
    assert len(DATA["plants"]) > 1000
    for name, group, x, y, owner, emissions in DATA["plants"]:
        assert 0 <= group < len(DATA["groups"]) and 0 < x < 975 and 0 < y < 610 and len(emissions) == len(YEARS)


def test_no_daily_prices_are_published():
    assert set(DATA) == {"status", "groups", "map", "months", "plants", "sources", "companies", "comparison", "sectors", "holdings"}


def test_the_page_keeps_its_warnings():
    assert "It does not represent a real market index or the broader investment market." in PAGE
    assert "Plants are in the USA" in PAGE and "CC BY 4.0" in PAGE


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("passed", name)
