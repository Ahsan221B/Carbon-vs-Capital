"""The stages of the matcher, their order, the tiers and the overrides."""

import pytest

from carboncap.matching import Company, KnownName, Matcher, Owner, match_all, tier_of

LEI_A, LEI_B, LEI_X = "AAAAAAAAAAAAAAAAAA11", "BBBBBBBBBBBBBBBBBB22", "XXXXXXXXXXXXXXXXXX99"
COMPANIES = [
    Company(1, "Southern Co", "SO", LEI_A, "4295904970"), Company(2, "Duke Energy Corp", "DUK", LEI_B),
    Company(3, "Vistra Corp", "VST"), Company(4, "Eagle Materials Inc", "EXP"), Company(5, "Warrior Met Coal Inc", "HCC"),
]
CHILDREN = [
    KnownName(1, "GEORGIA POWER COMPANY", "CHILDCHILDCHILDCHI01", "gleif_child"),
    KnownName(1, "ALABAMA POWER COMPANY", "CHILDCHILDCHILDCHI02", "gleif_child"),
    KnownName(2, "DUKE ENERGY OHIO, INC.", "CHILDCHILDCHILDCHI03", "gleif_child"),
]
# Enough other owners that power and energy count as common words
CROWD = [f"{word} {kind} LLC" for word in ("Alder", "Birch", "Cedar", "Elm", "Fir", "Hazel", "Larch", "Maple", "Oak", "Pine") for kind in ("Power", "Energy", "Generation", "Mining")]


@pytest.fixture(scope="module")
def matcher():
    return Matcher(COMPANIES, CHILDREN, CROWD)


def one(matcher, name, **details):
    row = match_all([Owner("E1", name, **details)], matcher)[0]
    return row["company_id"], row["method"], row["status"]


@pytest.mark.parametrize("name, details, expected", [
    ("A name that says nothing", {"lei": LEI_A}, (1, "lei", "accepted")),
    ("A name that says nothing", {"permid": "4295904970"}, (1, "permid", "accepted")),
    ("VISTRA CORP.", {}, (3, "exact_name", "accepted")),
    ("Georgia Pwr", {"lei": "CHILDCHILDCHILDCHI01"}, (1, "gleif_parent_lei", "accepted")),
    ("Georgia Power Co", {}, (1, "gleif_parent_name", "accepted")),
])
def test_each_exact_stage(matcher, name, details, expected):
    assert one(matcher, name, **details) == expected


def test_an_identifier_beats_a_name(matcher):
    assert one(matcher, "Vistra Corp", lei=LEI_A)[:2] == (1, "lei")


def test_the_name_of_a_subsidiary_is_not_enough_when_the_lei_says_otherwise(matcher):
    assert one(matcher, "Georgia Power Co", lei=LEI_X)[1] == "fuzzy_name"


def test_a_name_shared_by_two_companies_proves_nothing():
    twins = [KnownName(1, "River Power LLC", None, "gleif_child"), KnownName(2, "River Power LLC", None, "gleif_child")]
    company, method, status = one(Matcher(COMPANIES, twins, CROWD), "River Power LLC")
    assert method == "fuzzy_name" and status == "review"


@pytest.mark.parametrize("owner_type", ["person", "state", "state body", "unknown entity"])
def test_people_and_governments_are_never_matched(matcher, owner_type):
    assert one(matcher, "Southern Co", owner_type=owner_type) == (None, "not_a_company", "rejected")


# ---------- blocking and scores ----------

def test_blocking_needs_a_distinctive_word(matcher):
    assert [k.name for k in matcher.candidates("Georgia Renewable Power LLC")] == ["GEORGIA POWER COMPANY"]
    assert matcher.candidates("Green Power Generation LLC") == []
    assert one(matcher, "Green Power Generation LLC") == (None, "no_candidate", "rejected")


def test_the_score_is_symmetric_enough_and_bounded(matcher):
    assert matcher.score("Vistra Corp", "VISTRA CORP.") == 1.0
    assert matcher.score("Vistra Corp", "Duke Energy Corp") < 0.3
    assert matcher.score("", "Vistra Corp") == 0.0


def test_a_rare_word_counts_more_than_a_common_one(matcher):
    assert matcher.score("Duke Generation LLC", "Duke Energy Corp") > matcher.score("Alder Energy LLC", "Duke Energy Corp")


def test_a_typing_error_in_a_long_word_still_matches(matcher):
    assert matcher.score("Warrior Met Coal Inc", "Warriors Met Coal Inc") > 0.9


def test_a_near_identical_name_is_accepted_and_a_similar_one_goes_to_review(matcher):
    assert one(matcher, "Warrior Met Coal Mining LLC") == (5, "fuzzy_name", "accepted")
    # A coal company with no link to the cement company. No score can tell, so a person has to.
    assert one(matcher, "Eagle Specialty Materials LLC") == (4, "fuzzy_name", "review")


@pytest.mark.parametrize("score, expected", [
    (1.0, ("high", "accepted")), (0.9, ("high", "accepted")), (0.8999, ("medium", "review")),
    (0.75, ("medium", "review")), (0.7499, ("low", "rejected")), (0.0, ("low", "rejected")),
])
def test_tiers(score, expected):
    assert tier_of(score, high=0.9, medium=0.75) == expected


# ---------- ownership chain ----------

OWNERS = [Owner("P", "Vistra Corp"), Owner("M", "Middle Holdings LLC"), Owner("S", "Lakeside Station LLC")]


def by_key(rows):
    return {r["owner_key"]: r for r in rows}


def test_a_majority_parent_passes_its_company_down(matcher):
    rows = by_key(match_all(OWNERS, matcher, parents={"S": "M", "M": "P"}))
    assert (rows["S"]["company_id"], rows["S"]["method"], rows["S"]["matched_name"]) == (3, "ownership_chain", "Vistra Corp")


def test_an_unknown_share_only_asks_for_a_review(matcher):
    rows = by_key(match_all(OWNERS, matcher, hints={"S": "P"}))
    assert (rows["S"]["company_id"], rows["S"]["status"]) == (3, "review")


def test_owners_that_own_each_other_do_not_hang(matcher):
    rows = by_key(match_all(OWNERS, matcher, parents={"S": "M", "M": "S"}))
    assert rows["S"]["status"] == "rejected"


# ---------- overrides ----------

def override(key, decision, company_id=None):
    return {"owner_entity_id": key, "owner_name": "x", "decision": decision, "company_id": company_id}


def test_an_override_beats_an_identifier(matcher):
    owner = Owner("E1", "Southern Co", lei=LEI_A)
    row = match_all([owner], matcher, [override("E1", "match", 2)])[0]
    assert (row["company_id"], row["method"], row["status"], row["score"]) == (2, "analyst_override", "accepted", 1.0)
    assert (row["automatic_company_id"], row["automatic_method"]) == (1, "lei")


def test_no_match_removes_a_link(matcher):
    row = match_all([Owner("E1", "Southern Co", lei=LEI_A)], matcher, [override("E1", "no_match")])[0]
    assert (row["company_id"], row["status"], row["automatic_status"]) == (None, "rejected", "accepted")


def test_an_override_on_a_parent_reaches_its_subsidiaries(matcher):
    rows = by_key(match_all(OWNERS, matcher, [override("P", "no_match")], parents={"S": "P"}))
    assert rows["S"]["status"] == "rejected" and rows["S"]["automatic_company_id"] == 3


def test_an_override_on_one_owner_leaves_the_others_alone(matcher):
    plain = by_key(match_all(OWNERS, matcher))
    changed = by_key(match_all(OWNERS, matcher, [override("S", "match", 4)]))
    assert changed["S"]["company_id"] == 4
    assert {k: v for k, v in changed.items() if k != "S"} == {k: v for k, v in plain.items() if k != "S"}


def test_without_the_override_the_automatic_answer_is_back(matcher):
    with_it = match_all(OWNERS, matcher, [override("P", "match", 2)])
    without = match_all(OWNERS, matcher)
    assert by_key(with_it)["P"]["company_id"] == 2 and by_key(without)["P"]["company_id"] == 3


def test_a_rerun_gives_the_same_rows_in_any_input_order(matcher):
    again = Matcher(COMPANIES[::-1], CHILDREN[::-1], CROWD[::-1])
    assert match_all(OWNERS, matcher) == match_all(OWNERS[::-1], again)


def test_every_row_says_how_it_was_made(matcher):
    for row in match_all(OWNERS, matcher):
        assert row["method"] and row["matcher_version"] and 0 <= row["score"] <= 1
