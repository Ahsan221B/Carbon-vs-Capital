"""Give the emissions of a facility to listed companies, without counting anything twice (ADR 0009).

Walking up from the plant, the first listed company I meet gets the share. Whoever owns shares of
that company is an investor and gets nothing. Each route from that company down to the plant counts
once, however many investors stand above it.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass

from .ownership import Chain

ATTRIBUTION_VERSION = "1.0"


@dataclass(frozen=True)
class Attribution:
    source_id: int
    company_id: int
    share_reported: float  # from routes where every step has a percentage
    share_assumed: float  # from routes where I had to fill at least one step
    share_total: float
    basis: str  # reported, assumed or mixed
    routes: int
    was_scaled: bool  # the source claims more than 100%, so I scaled the shares down
    holder_key: str  # the owner on the longest route that made the link
    attribution_version: str = ATTRIBUTION_VERSION


def company_route(chain: Chain, company_of: Mapping[str, int], not_listed: Collection[str] = ()) -> tuple[int, int] | None:
    """The company that gets the share, and the position in the chain where its route starts.

    From the plant upwards I take the first owner that belongs to a company. If owners of the same
    company stand higher up, the route starts at the highest one, so that a parent with 60% of its
    subsidiary gets 60% and not everything. Another listed company ends the search.

    An owner in `not_listed` ends it too. An analyst has said that this owner does not belong to a
    listed company, so whoever the source puts above it has no claim on the plant.
    """
    company, start = None, None
    for i in range(len(chain.owners) - 1, -1, -1):
        if chain.owners[i] in not_listed:
            break
        found = company_of.get(chain.owners[i])
        if found is None:
            continue
        if company is None:
            company = found
        elif found != company:
            break
        start = i
    return None if company is None else (company, start)


def fill_unknown(chains: Iterable[Chain]) -> dict[tuple[str, str | None], tuple[float, bool]]:
    """The share of every step at one facility, and whether it was reported.

    What the known owners of a thing leave over is split equally between its owners with an unknown
    share. A single owner with an unknown share therefore counts as owning all of it.
    """
    holders: dict[str | None, dict[str, float | None]] = defaultdict(dict)
    for chain in chains:
        # None stands for the plant itself
        for parent, child, share in zip(chain.owners, (*chain.owners[1:], None), chain.shares):
            known = holders[child].get(parent)
            holders[child][parent] = share if known is None else known if share is None else max(known, share)
    filled = {}
    for child, parents in holders.items():
        unknown = [p for p, share in parents.items() if share is None]
        left = max(0.0, 1.0 - sum(share for share in parents.values() if share is not None))
        for parent, share in parents.items():
            filled[(parent, child)] = (left / len(unknown), False) if share is None else (share, True)
    return filled


def attribute_facility(chains: list[Chain], company_of: Mapping[str, int], not_listed: Collection[str] = ()) -> list[Attribution]:
    routes: dict[int, set[tuple[str, ...]]] = defaultdict(set)
    for chain in chains:
        found = company_route(chain, company_of, not_listed)
        if found:
            company, start = found
            routes[company].add(chain.owners[start:])
    if not routes:
        return []
    steps = fill_unknown(chains)
    shares: dict[int, list] = {}
    for company, found in routes.items():
        # A route that is only the lower end of a longer one is already inside it
        whole = [r for r in found if not any(len(o) > len(r) and o[-len(r):] == r for o in found)]
        reported = assumed = 0.0
        for route in whole:
            share, known = 1.0, True
            for parent, child in zip(route, (*route[1:], None)):
                value, is_reported = steps[(parent, child)]
                share, known = share * value, known and is_reported
            if known:
                reported += share
            else:
                assumed += share
        holder = min(whole, key=lambda r: (-len(r), r))[0]
        shares[company] = [reported, assumed, len(whole), holder]
    total = sum(r + a for r, a, *_ in shares.values())
    scale = 1 / total if total > 1 else 1.0
    out = []
    for company, (reported, assumed, count, holder) in sorted(shares.items()):
        if reported + assumed <= 0:
            continue  # the source lists some former owners with 0%
        reported, assumed = round(reported * scale, 6), round(assumed * scale, 6)
        basis = "mixed" if reported and assumed else "reported" if reported else "assumed"
        # Rounded percentages in the source can add up to a little over 100. That is not worth a flag.
        out.append(Attribution(chains[0].source_id, company, reported, assumed, round(reported + assumed, 6), basis, count, total > 1.005, holder))
    return out


def attribute(chains: Iterable[Chain], company_of: Mapping[str, int], not_listed: Collection[str] = ()) -> list[Attribution]:
    by_facility: dict[int, list[Chain]] = defaultdict(list)
    for chain in chains:
        by_facility[chain.source_id].append(chain)
    return [a for source_id in sorted(by_facility) for a in attribute_facility(by_facility[source_id], company_of, not_listed)]
