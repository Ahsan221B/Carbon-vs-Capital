"""Company names as they really appear in Climate TRACE, GLEIF and the SEC list."""

import pytest

from carboncap.names import normalise, owner_key


@pytest.mark.parametrize("left, right", [
    ("Consolidated Edison Inc", "CONSOLIDATED EDISON, INC."),
    ("Alliance Resource Operating Partners LP", "Alliance Resource Operating Partners, L.P."),
    ("Tenaska Georgia Partners LP", "TENASKA GEORGIA PARTNERS, L.P."),
    ("Louisville Gas & Electric Co", "LOUISVILLE GAS AND ELECTRIC COMPANY"),
    ("The Dow Chemical Company", "Dow Chemical Co"),
    ("Black Hills Corp", "BLACK HILLS CORP /SD/"),
    ("Public Service Elec & Gas Co", "PUBLIC SERVICE ELECTRIC AND GAS COMPANY"),
    ("Cemex Operaciones México SA de CV", "CEMEX OPERACIONES MEXICO, S.A. DE C.V."),
    ("Kinder Morgan  Inc", " kinder morgan inc "),
])
def test_spellings_of_the_same_company_are_equal(left, right):
    assert normalise(left) == normalise(right)


@pytest.mark.parametrize("left, right", [
    ("Duke Energy Ohio Inc", "Duke Energy Corp"),
    ("Georgia Power Co", "Georgia-Pacific LLC"),
    ("Southern Power Co", "Southern Co"),
])
def test_different_companies_stay_different(left, right):
    assert normalise(left) != normalise(right)


def test_a_name_of_only_legal_words_keeps_its_words():
    assert normalise("The Limited Company") == "the limited company"
    assert normalise(None) == ""


def test_the_key_is_the_entity_number_or_comes_from_the_name():
    assert owner_key("E100000001194", "Duke Energy Corp") == "E100000001194"
    assert owner_key(None, "Duke Energy Ohio Inc") == owner_key(None, "DUKE ENERGY OHIO, INC.")
    assert owner_key(None, "Duke Energy Ohio Inc") != owner_key(None, "Duke Energy Indiana LLC")
    assert len(owner_key(None, "Duke Energy Ohio Inc")) <= 20  # the width of the column in Azure SQL
