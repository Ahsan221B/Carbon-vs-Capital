"""Read the ownership paths of Climate TRACE.

A path such as `A -> B [80%] -> Plant [50%]` says that A owns 80% of B and that B owns 50% of the
plant. The percentage always belongs to the step that leads into the name it is written behind.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from .matching import Owner
from .names import owner_key

STEP = re.compile(r"^(?P<name>.*?)\s*\[(?P<share>[^\]]*)\]\s*$")
ARROW = re.compile(r"\s+->\s+")


@dataclass(frozen=True)
class Chain:
    """`owners` holds owner keys and runs from the top owner down to the one that holds the plant. `shares[i]` is what
    owner i holds of the next one, or of the plant for the last owner. None means unknown."""

    source_id: int
    owners: tuple[str, ...]
    shares: tuple[float | None, ...]


def parse_path(source_id: int, path: str) -> Chain:
    steps = ARROW.split(path.strip())
    if len(steps) < 2:
        raise ValueError(f"This is not an ownership path: {path!r}")
    names, shares = [steps[0].strip()], []
    for step in steps[1:]:
        match = STEP.match(step.strip())
        if not match:
            raise ValueError(f"A step without a share in {path!r}")
        names.append(match["name"].strip())
        number = match["share"].replace("%", "").strip()
        try:
            shares.append(round(float(number) / 100, 10))
        except ValueError:
            shares.append(None)
    return Chain(source_id, tuple(names[:-1]), tuple(shares))


def majority_parents(chains: Iterable[Chain]) -> dict[str, str]:
    """Owner to the one owner above it that holds more than half of it, where the source knows that.

    When the file names two different majority owners, for example before and after a sale, neither counts.
    """
    above: dict[str, set[str]] = defaultdict(set)
    for chain in chains:
        for parent, child, share in zip(chain.owners, chain.owners[1:], chain.shares):
            if share is not None and share > 0.5 and parent != child:
                above[child].add(parent)
    return {child: next(iter(parents)) for child, parents in above.items() if len(parents) == 1}


def sole_unknown_parents(chains: Iterable[Chain]) -> dict[str, str]:
    """Owner to the only owner above it in the whole file, when the share is unknown.

    That is a hint and not proof. PPL is still the only name above Talen Montana, years after it
    sold the company.
    """
    above: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for chain in chains:
        for parent, child, share in zip(chain.owners, chain.owners[1:], chain.shares):
            above[child][parent].add(share)
    return {
        child: next(iter(parents)) for child, parents in above.items()
        if len(parents) == 1 and next(iter(parents.values())) == {None} and child not in parents
    }


def read_owners(rows: Iterable[dict]) -> tuple[list[Owner], list[Chain]]:
    """Every owner named anywhere in a path, and every path with owner keys in place of names.

    The source describes only the top owner of a path. The ones below it are just names, so I look
    the name up among the top owners first and give it a key of its own only when it is not there.

    Silver turns placeholder names such as "unknown" into null. The path still has them.
    """
    rows = [{**r, "owner_name": r["owner_name"] or ARROW.split(r["ownership_path"].strip())[0].strip()} for r in rows]
    rows = sorted(rows, key=lambda r: (r["source_id"], r["ownership_path"]))
    names: dict[str, Counter] = defaultdict(Counter)
    details: dict[str, dict] = {}
    for r in rows:
        names[r["parent_entity_id"]][r["owner_name"]] += 1
        known = details.setdefault(r["parent_entity_id"], {})
        for target, column in (("owner_type", "owner_type"), ("lei", "owner_lei"), ("permid", "owner_permid"), ("country", "owner_hq_country")):
            known[target] = known.get(target) or r[column]
    by_name: dict[str, str] = {}
    for entity_id in sorted(names):
        for name in names[entity_id]:
            by_name.setdefault(clean_name(name), entity_id)
    owners = {
        key: Owner(key, min(counts, key=lambda n: (-counts[n], n)), **details[key]) for key, counts in names.items()
    }
    chains = []
    for r in rows:
        chain = parse_path(r["source_id"], r["ownership_path"])
        keys = [r["parent_entity_id"]]
        for name in chain.owners[1:]:
            key = by_name.get(clean_name(name)) or owner_key(None, name)
            owners.setdefault(key, Owner(key, name))
            keys.append(key)
        chains.append(Chain(chain.source_id, tuple(keys), chain.shares))
    return [owners[k] for k in sorted(owners)], chains


def clean_name(name: str) -> str:
    return " ".join(name.split())
