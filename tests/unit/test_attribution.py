"""Who gets the emissions of a plant. Most cases are real ones from Climate TRACE."""

import pytest

from carboncap.attribution import attribute
from carboncap.ownership import Chain, majority_parents, parse_path, read_owners, sole_unknown_parents


def shares(company_of, *paths):
    """{company: (reported, assumed)} for one plant. Owner names stand in for their keys."""
    return {a.company_id: (a.share_reported, a.share_assumed) for a in attribute([parse_path(7, p) for p in paths], company_of)}


def test_reading_a_path():
    chain = parse_path(7, "Berkshire Hathaway Inc -> PacifiCorp  [100.0%] -> Jim Bridger [66.67%]")
    assert chain == Chain(7, ("Berkshire Hathaway Inc", "PacifiCorp"), (1.0, 0.6667))
    assert parse_path(7, "Chevron Corp -> El Segundo [unknown %]").shares == (None,)
    with pytest.raises(ValueError):
        parse_path(7, "Chevron Corp")


def test_investors_above_the_company_get_nothing():
    assert shares(
        {"ConEd": 1, "ConEd NY": 1},
        "ConEd -> ConEd NY [100%] -> 59th Street [100%]",
        "Vanguard -> ConEd [12.13%] -> ConEd NY [100%] -> 59th Street [100%]",
        "small shareholder(s) -> ConEd [70.19%] -> ConEd NY [100%] -> 59th Street [100%]",
    ) == {1: (1.0, 0.0)}


def test_the_listed_company_closest_to_the_plant_wins():
    assert shares(
        {"Chevron": 1, "Berkshire": 2},
        "Chevron -> El Segundo [unknown %]", "Berkshire -> Chevron [6.7%] -> El Segundo [unknown %]",
    ) == {1: (0.0, 1.0)}


def test_a_shared_plant_is_split():
    assert shares(
        {"Southern": 1, "NextEra": 2},
        "Southern -> Mississippi Power [100%] -> Daniel [75.4%]", "NextEra -> FPL [100%] -> Daniel [24.6%]",
    ) == {1: (0.754, 0.0), 2: (0.246, 0.0)}


def test_a_parent_with_part_of_its_subsidiary_gets_only_that_part():
    # The subsidiary is matched to the same company. Its own route must not add 100% on top.
    assert shares(
        {"Parent": 1, "Sub": 1},
        "Parent -> Sub [60%] -> Plant [100%]", "Fund -> Sub [40%] -> Plant [100%]", "Sub -> Plant [100%]",
    ) == {1: (0.6, 0.0)}


def test_two_routes_to_the_same_plant_add_up():
    assert shares(
        {"Parent": 1}, "Parent -> Left [100%] -> Plant [30%]", "Parent -> Right [100%] -> Plant [20%]",
    ) == {1: (0.5, 0.0)}


def test_a_known_last_step_limits_an_unknown_one():
    assert shares({"PPL": 1}, "PPL -> Talen Montana [unknown %] -> Colstrip [15%]", "Avista -> Colstrip [15%]") == {1: (0.0, 0.15)}


def test_unknown_owners_share_what_the_known_ones_leave():
    assert shares(
        {"COP": 1, "OXY": 2},
        "COP -> Ingleside LP [unknown %] -> Ingleside [2%]", "OXY -> Ingleside LP [unknown %] -> Ingleside [2%]",
    ) == {1: (0.0, 0.01), 2: (0.0, 0.01)}
    assert shares({"A": 1}, "A -> Plant [unknown %]", "City -> Plant [70%]") == {1: (0.0, 0.3)}


def test_former_owners_with_zero_percent_are_left_out():
    assert shares({"LNT": 1, "WEC": 2}, "LNT -> Edgewater [100%]", "WEC -> Edgewater [0%]") == {1: (1.0, 0.0)}


def test_a_plant_never_gives_away_more_than_it_has():
    found = attribute([parse_path(7, "A -> Plant [80%]"), parse_path(7, "B -> Plant [60%]")], {"A": 1, "B": 2})
    assert sum(a.share_total for a in found) == pytest.approx(1.0, abs=1e-5)
    assert all(a.was_scaled for a in found)


def test_rounding_in_the_source_is_not_flagged():
    found = attribute([parse_path(7, "A -> Plant [66.67%]"), parse_path(7, "B -> Plant [33.34%]")], {"A": 1, "B": 2})
    assert not any(a.was_scaled for a in found)


def test_a_plant_without_a_listed_owner_gives_nothing():
    assert attribute([parse_path(7, "City of Holland -> 48th Street [100%]")], {"ConEd": 1}) == []


def test_an_owner_that_an_analyst_ruled_out_cuts_the_chain():
    # Climate TRACE gives all of OVEC to AEP, which really holds 43% of it
    path = parse_path(7, "AEP -> OVEC [100%] -> Kyger Creek [100%]")
    assert len(attribute([path], {"AEP": 1})) == 1
    assert attribute([path], {"AEP": 1}, not_listed={"OVEC"}) == []
    # A company below the ruled out owner keeps its share
    assert len(attribute([path], {"OVEC": 2}, not_listed={"AEP"})) == 1


def test_majority_parents():
    paths = ["A -> B [60%] -> Plant [1%]", "C -> B [40%] -> Plant [1%]", "D -> E [50%] -> Plant [1%]", "F -> G [unknown %] -> Plant [1%]"]
    assert majority_parents(parse_path(1, p) for p in paths) == {"B": "A"}
    assert sole_unknown_parents(parse_path(1, p) for p in paths) == {"G": "F"}


def test_two_majority_parents_cancel_each_other():
    assert majority_parents([parse_path(1, "Old -> Sub [100%] -> Plant [1%]"), parse_path(2, "New -> Sub [100%] -> Plant [1%]")]) == {}


def source(path, entity_id, **details):
    return {"source_id": 7, "ownership_path": path, "parent_entity_id": entity_id, "owner_name": path.split(" -> ")[0],
            "owner_type": None, "owner_lei": None, "owner_permid": None, "owner_hq_country": None, **details}


def test_an_owner_in_the_middle_of_a_chain_finds_its_own_entity():
    owners, chains = read_owners([
        source("Exelon  Corp -> Plant [10%]", "E1", owner_lei="L1"), source("Fund -> Exelon Corp [5%] -> Sub [100%] -> Plant [10%]", "E2"),
    ])
    keys = {o.owner_name: o.owner_key for o in owners}
    assert keys["Fund"] == "E2" and keys["Sub"].startswith("N") and len(owners) == 3
    assert ("E2", "E1", keys["Sub"]) in [c.owners for c in chains]


def test_an_owner_whose_name_became_null_in_silver():
    row = {**source("unknown -> Plant [40%]", "E5"), "owner_name": None}
    owners, chains = read_owners([row])
    assert [o.owner_name for o in owners] == ["unknown"] and chains[0].owners == ("E5",)
