"""The report may only use fields that exist, and it has to keep its warnings."""
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DISCLAIMER = (
    "The benchmark is a simulated portfolio of 87 companies across carbon-intensive sectors. "
    "It does not represent a real market index or the broader investment market."
)


def load_report():
    spec = importlib.util.spec_from_file_location("build_report", ROOT / "powerbi" / "build_report.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REPORT = load_report()
MODEL = "\n".join(p.read_text() for p in sorted((ROOT / "powerbi" / "model").glob("*.tmdl")))
VIEWS = "\n".join(p.read_text() for p in sorted((ROOT / "sql" / "snowflake").glob("*.sql"))).upper()


def used_fields():
    fields = set()
    for page in REPORT.secs:
        for box in page["visualContainers"]:
            query = json.loads(box["config"])["singleVisual"].get("prototypeQuery")
            if not query:
                continue
            tables = {f["Name"]: f["Entity"] for f in query["From"]}
            for item in query["Select"]:
                item = item.get("Aggregation", {}).get("Expression", item)
                kind = "Measure" if "Measure" in item else "Column"
                table = tables[item[kind]["Expression"]["SourceRef"]["Source"]]
                fields.add((kind, table, item[kind]["Property"]))
    return fields


def page_text():
    return "\n".join(
        run["value"]
        for page in REPORT.secs
        for box in page["visualContainers"]
        for part in json.loads(box["config"])["singleVisual"].get("objects", {}).get("general", [])
        for paragraph in part["properties"].get("paragraphs", [])
        for run in paragraph["textRuns"]
    )


def test_every_measure_exists():
    names = set(re.findall(r"measure '([^']+)'", MODEL))
    assert {f for k, _, f in used_fields() if k == "Measure"} <= names


def test_every_column_exists():
    in_model = set(re.findall(r"^\s*column '?(\w+)'?", MODEL, re.M))
    missing = [
        (t, f)
        for k, t, f in used_fields()
        if k == "Column" and f not in in_model and not (t in VIEWS and re.search(rf"\b{f}\b", VIEWS))
    ]
    assert not missing


def test_pages_and_warnings():
    assert [p["displayName"] for p in REPORT.secs] == [
        "Overview", "League table", "Carbon and share prices", "Portfolio", "Notes",
    ]
    text = page_text()
    assert DISCLAIMER in text
    assert "no investment advice" in text
    assert text.count("USA and") >= 3


def test_league_table_shows_the_note_next_to_the_intensity():
    league = json.dumps(REPORT.secs[1])
    assert "Carbon intensity" in league and "Company note" in league
