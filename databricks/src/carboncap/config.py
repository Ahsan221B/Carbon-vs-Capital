"""Names and paths used by every job, kept in one place."""

CATALOG = "carbon_capital"
LANDING = f"/Volumes/{CATALOG}/landing/raw"
CHECKPOINTS = f"/Volumes/{CATALOG}/bronze/checkpoints"

# Climate TRACE subsectors in scope for version 1 (ADR 0005)
IN_SCOPE_SUBSECTORS = [
    "electricity-generation", "oil-and-gas-production", "oil-and-gas-refining",
    "oil-and-gas-transport", "coal-mining", "chemicals", "other-chemicals",
    "petrochemical-steam-cracking", "iron-and-steel", "other-metals", "aluminum",
    "cement", "lime", "glass", "copper-mining", "iron-mining",
]

# These subsectors are regions and not plants, so Climate TRACE has no owners for them (ADR 0005)
WITHOUT_OWNERS = ["oil-and-gas-production", "oil-and-gas-transport"]


def table(layer: str, name: str) -> str:
    return f"{CATALOG}.{layer}.{name}"
