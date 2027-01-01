"""Match Climate TRACE owners to the listed companies in my universe (FR14, brief section 6).

The order of the stages is the order of trust:

1. analyst override
2. identifier: the owner has the LEI or PermID of a company
3. exact name: the cleaned names are identical
4. GLEIF parent: the owner, by LEI or exact name, is a consolidated subsidiary of a company
5. ownership chain: Climate TRACE says that a matched owner holds more than half of it
6. fuzzy name, only between names that share a distinctive word

The first stage that gives an answer wins. Everything here is plain Python on a few thousand
names, so it runs on the driver and the tests need neither Spark nor Azure.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from math import log

from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler

from .names import normalise

# Goes up whenever a change here can change a match. It is stored on every row.
MATCHER_VERSION = "1.0"

# Chosen on the labelled set, see eval/README.md
HIGH = 0.90
MEDIUM = 0.75
# Scores of the stages that are not about names. They order the stages by trust and are not probabilities.
CHAIN_SCORE = 0.93
HINT_SCORE = 0.80

NOT_COMPANIES = {"person", "state", "state body", "unknown entity"}
# A word found in more than this share of all names, such as power or energy, can't start a comparison
COMMON_WORD = 0.01


@dataclass(frozen=True)
class Owner:
    owner_key: str
    owner_name: str
    owner_type: str | None = None
    lei: str | None = None
    permid: str | None = None
    country: str | None = None


@dataclass(frozen=True)
class Company:
    company_id: int
    company_name: str
    ticker: str
    lei: str | None = None
    permid: str | None = None


@dataclass(frozen=True)
class KnownName:
    """A name that belongs to a company: its own, or the one of a subsidiary."""

    company_id: int
    name: str
    lei: str | None = None
    source: str = "company"  # company or gleif_child


@dataclass(frozen=True)
class Match:
    owner_key: str
    owner_name: str
    company_id: int | None  # the best candidate, also when the row was not accepted
    method: str
    score: float
    tier: str  # high, medium or low
    status: str  # accepted, review or rejected
    matched_name: str | None
    runner_up_company_id: int | None = None
    runner_up_score: float | None = None
    matcher_version: str = MATCHER_VERSION


def tier_of(score: float, high: float = HIGH, medium: float = MEDIUM) -> tuple[str, str]:
    if score >= high:
        return "high", "accepted"
    if score >= medium:
        return "medium", "review"
    return "low", "rejected"


class Matcher:
    def __init__(self, companies: Iterable[Company], children: Iterable[KnownName] = (),
                 corpus: Iterable[str] = (), high: float = HIGH, medium: float = MEDIUM):
        """`corpus` holds the names of all owners. Together with the known names it tells me which words are common."""
        self.high, self.medium = high, medium
        self.companies = {c.company_id: c for c in companies}
        self.known = [KnownName(c.company_id, c.company_name, c.lei) for c in self.companies.values()]
        self.known += [k for k in children if k.company_id in self.companies]
        self.by_lei = {c.lei: c.company_id for c in self.companies.values() if c.lei}
        self.by_permid = {c.permid: c.company_id for c in self.companies.values() if c.permid}
        self.child_lei = {k.lei: k for k in self.known if k.source == "gleif_child" and k.lei}
        self.own_name = self._unique_names("company")
        self.child_name = self._unique_names("gleif_child")
        self.names = {normalise(n) for n in corpus} | {normalise(k.name) for k in self.known}
        self.words, self.block = self._index()

    def _unique_names(self, source: str) -> dict[str, KnownName]:
        """Cleaned name to company. A name that two companies share proves nothing, so it is left out."""
        found: dict[str, dict[int, KnownName]] = defaultdict(dict)
        for k in self.known:
            if k.source == source:
                found[normalise(k.name)].setdefault(k.company_id, k)
        return {name: next(iter(owners.values())) for name, owners in found.items() if len(owners) == 1}

    def _index(self) -> tuple[Counter, dict[str, list[int]]]:
        """For each word, the number of names that use it, and the known names to compare with."""
        counts = Counter(word for name in self.names for word in set(name.split()))
        limit = max(COMMON_WORD * len(self.names), 5)
        block = defaultdict(list)
        for i, k in enumerate(self.known):
            for word in set(normalise(k.name).split()):
                if counts[word] <= limit and len(word) > 1:
                    block[word].append(i)
        return counts, block

    def candidates(self, name: str) -> list[KnownName]:
        """Blocking: only names that share at least one distinctive word with the owner."""
        found = {i for word in set(normalise(name).split()) for i in self.block.get(word, ())}
        return [self.known[i] for i in sorted(found)]

    def _weight(self, words: Iterable[str]) -> float:
        """Rare words weigh more than common ones. One that is nowhere else counts as the rarest."""
        return sum(log((1 + len(self.names)) / max(self.words[w], 1)) for w in words)

    def score(self, owner: str, known: str) -> float:
        """Between 0 and 1. Half is how alike the spelling is, half is how much of the rare words they share.

        Spelling alone rates "Southern Power" and "Southern Copper" as nearly the same. The second
        half looks at each word, so a rare word that only one side has costs a lot. It is the mean
        of two questions: how much of both names is shared, and how much of the known name is in
        the owner. The second one keeps "Vistra Asset Co" close to "Vistra Corp".
        """
        a, b = normalise(owner), normalise(known)
        if not a or not b:
            return 0.0
        spelling = (fuzz.token_sort_ratio(a, b) / 100 + fuzz.token_set_ratio(a, b) / 100 + JaroWinkler.similarity(a, b)) / 3
        left, right = set(a.split()), set(b.split())
        pairs = self._shared(left, right)
        shared = self._weight(pairs.values())
        both = self._weight(right) + self._weight(left - set(pairs))
        words = (shared / both + shared / self._weight(right)) / 2 if shared else 0.0
        return round((spelling + words) / 2, 4)

    @staticmethod
    def _shared(left: set[str], right: set[str]) -> dict[str, str]:
        """Words that are on both sides, as left to right, allowing for a typing error in a long word."""
        pairs = {w: w for w in left & right}
        rest = right - left
        for word in sorted(left - right):
            close = [r for r in rest if min(len(word), len(r)) >= 6 and JaroWinkler.similarity(word, r) >= 0.94]
            if close:
                pairs[word] = max(close, key=lambda r: (JaroWinkler.similarity(word, r), r))
                rest = rest - {pairs[word]}
        return pairs

    def exact(self, owner: Owner) -> Match | None:
        """Stages 2 to 4. None means that the owner needs the weaker stages."""
        def found(company_id, method, score, name):
            tier, status = tier_of(score, self.high, self.medium)
            return Match(owner.owner_key, owner.owner_name, company_id, method, score, tier, status, name)

        name = normalise(owner.owner_name)
        if owner.owner_type in NOT_COMPANIES:
            return found(None, "not_a_company", 0.0, None)
        for value, index, method in ((owner.lei, self.by_lei, "lei"), (owner.permid, self.by_permid, "permid")):
            if value and value in index:
                company = self.companies[index[value]]
                return found(company.company_id, method, 1.0, company.company_name)
        if name in self.own_name:
            return found(self.own_name[name].company_id, "exact_name", 0.99, self.own_name[name].name)
        if owner.lei and owner.lei in self.child_lei:
            child = self.child_lei[owner.lei]
            return found(child.company_id, "gleif_parent_lei", 0.98, child.name)
        # An owner with an LEI of its own that is not in the family is a different body with the same name
        if not owner.lei and name in self.child_name:
            child = self.child_name[name]
            return found(child.company_id, "gleif_parent_name", 0.95, child.name)
        return None

    def fuzzy(self, owner: Owner) -> Match:
        best: dict[int, tuple[float, str]] = {}
        for k in self.candidates(owner.owner_name):
            value = self.score(owner.owner_name, k.name)
            if k.company_id not in best or value > best[k.company_id][0]:
                best[k.company_id] = (value, k.name)
        ranked = sorted(best.items(), key=lambda item: (-item[1][0], item[0]))
        if not ranked:
            return Match(owner.owner_key, owner.owner_name, None, "no_candidate", 0.0, "low", "rejected", None)
        company_id, (value, matched) = ranked[0]
        tier, status = tier_of(value, self.high, self.medium)
        second = ranked[1] if len(ranked) > 1 else None
        # Two companies fit almost equally well, so a person has to choose
        if status == "accepted" and second and value - second[1][0] < 0.05:
            tier, status = "medium", "review"
        return Match(
            owner.owner_key, owner.owner_name, company_id, "fuzzy_name", value, tier, status, matched,
            second[0] if second else None, second[1][0] if second else None,
        )


def override_match(owner: Owner, decision: dict) -> Match:
    """A decision by an analyst. A no_match is accepted knowledge too: the owner is not a listed company."""
    is_match = decision["decision"] == "match"
    return Match(owner.owner_key, owner.owner_name, decision["company_id"] if is_match else None, "analyst_override", 1.0,
                 "high", "accepted" if is_match else "rejected", None)


def _resolve(owners: list[Owner], matcher: Matcher, overrides: dict[str, dict], parents: dict[str, str], hints: dict[str, str]) -> dict[str, Match]:
    found: dict[str, Match] = {}
    for o in owners:
        m = override_match(o, overrides[o.owner_key]) if o.owner_key in overrides else matcher.exact(o)
        if m:
            found[o.owner_key] = m
    settled = dict(found)
    by_key = {o.owner_key: o for o in owners}
    for o in owners:
        if o.owner_key in settled:
            continue
        # Climb until an owner is settled. Each step is a majority, and a loop ends the climb.
        parent, seen = parents.get(o.owner_key), {o.owner_key}
        while parent and parent not in seen and parent not in settled:
            seen.add(parent)
            parent = parents.get(parent)
        above = settled.get(parent) if parent else None
        if above and above.status == "accepted":
            found[o.owner_key] = Match(o.owner_key, o.owner_name, above.company_id, "ownership_chain", CHAIN_SCORE, *tier_of(CHAIN_SCORE, matcher.high, matcher.medium), by_key[parent].owner_name)
        else:
            found[o.owner_key] = matcher.fuzzy(o)
    # The share is unknown, so this can only ever ask a person to look
    for o in owners:
        above = found.get(hints.get(o.owner_key, ""))
        if above and above.status == "accepted" and found[o.owner_key].status != "accepted" and o.owner_key not in overrides:
            score = max(HINT_SCORE, matcher.medium)
            if found[o.owner_key].score < score and o.owner_type not in NOT_COMPANIES:
                found[o.owner_key] = Match(o.owner_key, o.owner_name, above.company_id, "ownership_chain_unknown_share", score, "medium", "review", above.owner_name)
    return found


def match_all(owners: Iterable[Owner], matcher: Matcher, overrides: Iterable[dict] = (), parents: dict[str, str] | None = None,
              hints: dict[str, str] | None = None) -> list[dict]:
    """One row per owner, always in the same order.

    The answer without any override stays next to the final one, so it is always visible what an
    analyst changed. `parents` maps an owner to the one that holds more than half of it, and `hints`
    to the only one named above it when the share is unknown.
    """
    owners, parents, hints = sorted(owners, key=lambda o: o.owner_key), parents or {}, hints or {}
    decided = {o["owner_entity_id"]: o for o in overrides}
    automatic = _resolve(owners, matcher, {}, parents, hints)
    final = _resolve(owners, matcher, decided, parents, hints) if decided else automatic
    return [
        {**asdict(final[k]), "automatic_company_id": automatic[k].company_id, "automatic_method": automatic[k].method, "automatic_status": automatic[k].status}
        for k in (o.owner_key for o in owners)
    ]
