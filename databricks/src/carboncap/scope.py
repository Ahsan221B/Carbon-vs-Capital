"""For which companies does a carbon intensity make sense? (ADR 0021)

The answer follows from what a company does: its sector, its SIC code, and a short list of
exceptions where the code is misleading. It never looks at the emissions or the revenue.
"""

from __future__ import annotations

CORE, PARTIAL, OUTSIDE = "core", "partial", "outside"

CORE_SIC = {
    "4911": "Produces electricity", "4931": "Produces electricity", "4900": "Produces electricity",
    "1220": "Mines coal", "1221": "Mines coal", "3312": "Makes steel", "2911": "Refines oil", "3241": "Makes cement",
}
PARTIAL_SIC = {
    "1311": "Produces oil and gas, and production has no owners in the source",
    "4610": "Moves oil and gas, and transport has no owners in the source",
    "4922": "Moves oil and gas, and transport has no owners in the source",
    "4923": "Moves oil and gas, and transport has no owners in the source",
    "4924": "Moves oil and gas, and transport has no owners in the source",
    "4932": "Distributes gas, and the gas network is not in my data",
    "1000": "Most of its mining is not in my data", "1040": "Most of its mining is not in my data",
    "1400": "Most of its mining is not in my data", "3334": "Most of its plants are outside the USA",
}
EXCEPTIONS = {
    "CLF": (CORE, "Makes steel, although it is registered as a miner"),
    "PARR": (CORE, "Refines oil, although it is registered as a producer"),
    "BDCO": (CORE, "Refines oil, although it is registered as a producer"),
    "XOM": (PARTIAL, "Produces a lot of oil and gas, and production has no owners in the source"),
    "CVX": (PARTIAL, "Produces a lot of oil and gas, and production has no owners in the source"),
    "COP": (PARTIAL, "Produces oil and gas, although it is registered as a refiner"),
    "CODQL": (PARTIAL, "Its largest mine is in Australia"),
    "SXC": (PARTIAL, "Makes coke, and its ovens are not in my data"),
    "NC": (PARTIAL, "Runs mines for its customers, so its revenue is small for the coal it mines"),
}
CHEMICALS = "About half of the emissions in other chemicals are missing in the facility data"


def scope_fit(ticker: str, sector: str, sic: str | None) -> tuple[str, str]:
    """The scope fit of a company and the reason for it."""
    if sector == "other":
        return OUTSIDE, "Its main business is outside of the sectors I study"
    if ticker in EXCEPTIONS:
        return EXCEPTIONS[ticker]
    if sector == "chemicals":
        return PARTIAL, CHEMICALS
    if sic in CORE_SIC:
        return CORE, CORE_SIC[sic]
    if sic in PARTIAL_SIC:
        return PARTIAL, PARTIAL_SIC[sic]
    # A company with an unknown code must not slip into a ranking unnoticed
    return PARTIAL, "I have not looked at this kind of business yet"
