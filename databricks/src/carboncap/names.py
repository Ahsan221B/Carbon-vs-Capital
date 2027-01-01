"""Clean company names so that two spellings of the same company look the same (brief, section 6)."""

from __future__ import annotations

import hashlib
import re
import unicodedata

# Words that say what kind of legal body it is and nothing about which one
LEGAL = {
    "inc", "incorporated", "corp", "corporation", "co", "company", "companies", "llc", "ltd", "limited", "plc",
    "lp", "llp", "lllp", "nv", "bv", "sa", "sab", "se", "ag", "gmbh", "kg", "spa", "ab", "asa", "oyj", "pte", "pty", "ulc", "the",
}
# Words written in several ways. Only spellings that always mean the same thing belong here.
SAME = {
    "intl": "international", "mfg": "manufacturing", "pwr": "power", "elec": "electric", "assn": "association",
    "coop": "cooperative", "govt": "government", "svc": "service", "svcs": "services", "svce": "service",
    "gen": "generation", "natl": "national", "bros": "brothers", "hldgs": "holdings", "hldg": "holding",
}
# A letter pair such as L.L.C. falls apart into single letters when the dots go, so I join those first
DOTTED = re.compile(r"\b(?:[a-z]\.){2,}(?![a-z]{2})[a-z]?")


def tokens(name: str | None) -> list[str]:
    """The cleaned words of a name, in order, without legal forms."""
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    text = re.sub(r"\s/[a-z]{2,3}/?$", "", text)  # SEC adds the state, like /DE/
    text = re.sub(r"\(formerly[^)]*\)", " ", text)
    text = DOTTED.sub(lambda m: m[0].replace(".", ""), text)
    text = text.replace("&", " and ").replace("'", "")
    words = [SAME.get(w, w) for w in re.sub(r"[^a-z0-9]+", " ", text).split()]
    kept = [w for w in words if w not in LEGAL]
    # "The Company Inc" would lose everything. A name I can't clean keeps its words.
    return kept or words


def normalise(name: str | None) -> str:
    """Cleaned name as one string. "and" goes as well, because half of the sources leave it out."""
    words = tokens(name)
    return " ".join([w for w in words if w != "and"] or words)


def owner_key(entity_id: str | None, name: str) -> str:
    """Climate TRACE gives an entity number to most owners. The ones in the middle of a chain only
    have a name, so I derive a number from it. It fits the 20 characters of analyst_overrides."""
    return entity_id or "N" + hashlib.sha256(normalise(name).encode()).hexdigest()[:15].upper()
