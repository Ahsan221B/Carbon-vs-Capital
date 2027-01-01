"""Precision and recall of the owner matching against the labelled set.

    python eval/evaluate.py

It reads owner_labels.csv (the truth) and predictions.csv (what the matcher said, copied from
silver.owner_company_match) and prints three views of the same numbers:

* reviewed: the labels that started without a document and went through a review. The column
  checked_by says how: two reviews, document or best guess.
* with a document: labels that rest on a document the matcher did not use.
* all labels: both groups together. This is the result I quote.

The numbers measure the automatic matching. Decisions in research.analyst_overrides are not part of
them, because an override would correct the very errors I want to count.

To change a label, fill in checked_label with a ticker or the word none, say in checked_by how it
was checked, and run the script again.
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from math import sqrt
from pathlib import Path

HERE = Path(__file__).parent


def read(name: str) -> list[dict]:
    with open(HERE / name, encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def views(labels: list[dict]) -> dict[str, list[dict]]:
    """Each view is a list of labels with the truth it uses. A reviewed label beats the draft."""
    final = [{**r, "truth": (r["checked_label"] or r["draft_label"]).strip()} for r in labels]
    return {
        "reviewed": [r for r in final if r["checked_label"].strip()],
        "with a document": [r for r in final if r["needs_check"] == "no" or r["checked_by"] == "document"],
        "all labels": final,
    }


def wilson(hits: float, total: float, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a share. It stays honest when the sample is small or the share is close to 1."""
    if not total:
        return 0.0, 1.0
    p = hits / total
    centre, spread = p + z * z / (2 * total), z * sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return (centre - spread) / (1 + z * z / total), min(1.0, (centre + spread) / (1 + z * z / total))


def accepts(p: dict, threshold: float | None) -> bool:
    """What the matcher accepted, or what it would accept with another threshold for similar names."""
    if threshold is None or p["method"] != "fuzzy_name":
        return p["status"] == "accepted"
    return float(p["score"]) >= threshold


def score(rows: list[dict], predictions: dict[str, dict], threshold: float | None = None, weighted: bool = False) -> dict:
    """Counts of right, wrong and missed links. With weights, every stratum counts as often as it exists."""
    sampled = defaultdict(int)
    for r in rows:
        sampled[r["stratum"]] += 1
    out = defaultdict(float)
    for r in rows:
        weight = int(r["stratum_size"]) / sampled[r["stratum"]] if weighted else 1.0
        p = predictions[r["owner_key"]]
        accepted = accepts(p, threshold)
        right = accepted and p["ticker"] == r["truth"]
        out["tp"] += weight * right
        out["fp"] += weight * (accepted and not right)
        out["fn"] += weight * (r["truth"] != "none" and not right)
    out["precision"] = out["tp"] / (out["tp"] + out["fp"]) if out["tp"] + out["fp"] else float("nan")
    out["recall"] = out["tp"] / (out["tp"] + out["fn"]) if out["tp"] + out["fn"] else float("nan")
    return dict(out)


def main() -> int:
    labels, predictions = read("owner_labels.csv"), {p["owner_key"]: p for p in read("predictions.csv")}
    for name, rows in views(labels).items():
        print(f"\n== {name}: {len(rows)} labels")
        if not rows:
            print("No label is in this group yet.")
            continue
        for part in ("tune", "test", "both"):
            some = [r for r in rows if part in ("both", r["split"])]
            s = score(some, predictions)
            low, high = wilson(s["tp"], s["tp"] + s["fp"])
            w = score(some, predictions, weighted=True)
            print(f"{part:5} precision {s['precision']:.3f} ({low:.3f} to {high:.3f}), recall {s['recall']:.3f}, "
                  f"right {s['tp']:.0f}, wrong {s['fp']:.0f}, missed {s['fn']:.0f}. Weighted to all owners: precision {w['precision']:.3f}, recall {w['recall']:.3f}")
        groups = defaultdict(list)
        for r in rows:
            if accepts(predictions[r["owner_key"]], None):
                groups[predictions[r["owner_key"]]["method"]].append(r)
        print("  accepted by stage: " + ", ".join(
            f"{m} {sum(predictions[r['owner_key']]['ticker'] == r['truth'] for r in g)} of {len(g)}" for m, g in sorted(groups.items())))

    print("\n== threshold for similar names, tune part of all labels. Identifiers, exact names and chains stay as they are")
    names = [r for r in views(labels)["all labels"] if r["split"] == "tune" and predictions[r["owner_key"]]["method"] == "fuzzy_name"]
    print("accept from   right   wrong")
    for step in range(95, 55, -5):
        above = [r for r in names if float(predictions[r["owner_key"]]["score"]) >= step / 100]
        right = sum(predictions[r["owner_key"]]["ticker"] == r["truth"] for r in above)
        print(f"{step / 100:11.2f} {right:7} {len(above) - right:7}")

    print("\n== errors, all labels")
    for r in views(labels)["all labels"]:
        p = predictions[r["owner_key"]]
        if accepts(p, None) and p["ticker"] != r["truth"]:
            print(f"wrong   {r['owner_name']}: matched {p['ticker']} by {p['method']}, label {r['truth']}. {r['note']}")
    for r in views(labels)["all labels"]:
        p = predictions[r["owner_key"]]
        if r["truth"] != "none" and p["status"] != "accepted":
            print(f"missed  {r['owner_name']}: label {r['truth']}, {p['status']} with {p['method']} {p['score']} for {p['ticker'] or 'nobody'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
