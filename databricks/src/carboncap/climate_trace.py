"""Unpack the Climate TRACE country package.

The package is a 400 MB zip that grows to more than 13 GB, and most of that is cattle data and
confidence files that version 1 does not use. I keep the original zip in landing untouched and
unpack only the files that bronze needs.
"""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path

FILE_NAME = re.compile(
    r"^(?P<subsector>[a-z0-9-]+)_(?P<kind>emissions_sources_ownership|emissions_sources_confidence|emissions_sources|country_emissions)_v(?P<release>\d+_\d+_\d+)\.csv$"
)


def classify(member: str, in_scope: list[str]) -> tuple[str, str] | None:
    """Return (kind, file name) for a zip member I want, or None."""
    name = member.rsplit("/", 1)[-1]
    match = FILE_NAME.match(name)
    if not match:
        return None
    kind, subsector = match["kind"], match["subsector"]
    if kind == "country_emissions":
        return kind, name
    if kind in ("emissions_sources", "emissions_sources_ownership") and subsector in in_scope:
        return kind, name
    return None


def unpack(zip_path: Path, target: Path, in_scope: list[str]) -> dict[str, int]:
    """Write the wanted files to target/<kind>/<run folder>/ and count them per kind."""
    counts: dict[str, int] = {}
    run_folder = Path(*zip_path.parts[-3:-1])  # ingest_date=.../run_id=...
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.namelist():
            wanted = classify(member, in_scope)
            if not wanted:
                continue
            kind, name = wanted
            folder = target / kind / run_folder
            folder.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, open(folder / name, "wb") as sink:
                shutil.copyfileobj(source, sink, 8 * 1024 * 1024)
            counts[kind] = counts.get(kind, 0) + 1
    if not counts:
        raise ValueError(f"No expected files found in {zip_path}. Did the package layout change?")
    return counts
