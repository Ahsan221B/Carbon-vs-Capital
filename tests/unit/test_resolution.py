"""The whole matching step on a small world, from rows to tables."""

from datetime import date

from carboncap import resolution as r
from carboncap import silver as s
from carboncap.delta import upsert

LEI = "AAAAAAAAAAAAAAAAAA11"
COMPANIES = [
    {"company_id": 1, "company_name": "Southern Co", "ticker": "SO", "lei": LEI, "permid": None},
    {"company_id": 2, "company_name": "Vistra Corp", "ticker": "VST", "lei": None, "permid": None},
]
CHILDREN = [{"parent_lei": LEI, "lei": "CHILDCHILDCHILDCHI01", "legal_name": "GEORGIA POWER COMPANY"},
            {"parent_lei": "SOMEBODYELSESLEIXX22", "lei": "CHILDCHILDCHILDCHI02", "legal_name": "OTHER POWER COMPANY"}]


def own(source_id, entity_id, path, owner_type="legal entity", lei=None):
    return {"source_id": source_id, "parent_entity_id": entity_id, "owner_name": path.split(" -> ")[0], "owner_type": owner_type,
            "owner_lei": lei, "owner_permid": None, "owner_hq_country": "USA", "ownership_path": path}


OWNERSHIP = [
    own(1, "E1", "Southern Co -> Georgia Power Co [100%] -> Bowen [100%]", lei=LEI),
    own(1, "E9", "Vanguard -> Southern Co [8%] -> Georgia Power Co [100%] -> Bowen [100%]"),
    own(2, "E2", "City of Holland -> 48th Street [100%]", owner_type="state"),
    own(3, "E3", "Lakeside Holdings LLC -> Lakeside [50%]"),
    own(4, "E4", "Vistra Asset Holdings LLC -> Ennis [100%]"),
]
TEST_OWNER = {"owner_entity_id": "ZZTEST01", "owner_name": "ZZ TEST Vistra Corp", "decision": "match", "company_id": 1}


def run(overrides=()):
    matches, shares = r.resolve(OWNERSHIP, COMPANIES, CHILDREN, overrides)
    return {m["owner_key"]: m for m in matches}, {(a["source_id"], a["company_id"]): a["share_total"] for a in shares}


def test_from_rows_to_shares():
    matches, shares = run()
    assert shares == {(1, 1): 1.0}
    assert matches["E1"]["status"] == "accepted" and matches["E3"]["status"] == "rejected"
    assert matches["E1"]["facilities"] == 1


def test_an_override_changes_the_attribution_and_removing_it_changes_it_back():
    before = run()
    matches, shares = run([{"owner_entity_id": "E3", "owner_name": "Lakeside Holdings LLC", "decision": "match", "company_id": 2}])
    assert matches["E3"]["method"] == "analyst_override" and shares == {(1, 1): 1.0, (3, 2): 0.5}
    assert run() == before


def test_no_match_on_a_subsidiary_takes_the_plant_away_from_its_parent():
    key = next(k for k, m in run()[0].items() if m["owner_name"] == "Georgia Power Co")
    matches, shares = run([{"owner_entity_id": key, "owner_name": "Georgia Power Co", "decision": "no_match", "company_id": None}])
    assert shares == {} and matches["E1"]["status"] == "accepted"


def test_an_override_for_an_unknown_owner_gets_a_row_and_no_emissions():
    matches, shares = run([TEST_OWNER])
    row = matches["ZZTEST01"]
    assert (row["company_id"], row["method"], row["facilities"]) == (1, "analyst_override", 0)
    assert row["automatic_company_id"] == 2  # the name alone points somewhere else, and the analyst wins
    assert shares == run()[1]
    # Nobody else changes, not even the score of an owner with a similar name
    assert {k: m for k, m in matches.items() if k != "ZZTEST01"} == run()[0]


def test_children_arrive_as_one_json_line_per_company(spark):
    line = ('{"parent_lei": "%s", "data": [{"id": "529900T8BM49AURSDO55", "attributes": {"entity": {"legalName": {"name": "GEORGIA POWER COMPANY"}, '
            '"legalAddress": {"country": "US"}, "status": "ACTIVE"}}}]}\n{"parent_lei": "%s", "data": []}' % (LEI, LEI[:-2] + "33"))
    schema = "value string, _batch_id string, _source_file string, _ingested_at timestamp"
    from datetime import datetime
    old = (line.replace("GEORGIA", "FORMER"), "b1", "f1", datetime(2027, 1, 1))
    new = (line, "b2", "f2", datetime(2027, 1, 2))
    found = s.lei_child(spark.createDataFrame([old, new], schema)).collect()
    assert [(c.parent_lei, c.legal_name) for c in found] == [(LEI, "GEORGIA POWER COMPANY")]


def test_coverage_counts_every_ton_once(spark):
    emissions = spark.createDataFrame(
        [(1, date(2024, 1, 1), "electricity-generation", 100.0), (2, date(2024, 1, 1), "electricity-generation", 50.0), (9, date(2024, 1, 1), "oil-and-gas-production", 30.0)],
        "source_id bigint, month_start date, subsector string, emissions_tco2e double")
    shares = spark.createDataFrame([(1, 1, 0.5, 0.1, 0.6), (1, 2, 0.2, 0.0, 0.2)], "source_id bigint, company_id int, share_reported double, share_assumed double, share_total double")
    rows = {c.subsector: c for c in r.coverage(emissions, shares).collect()}
    power = rows["electricity-generation"]
    assert (power.emissions_tco2e, power.attributed_reported_tco2e, round(power.attributed_total_tco2e, 6)) == (150.0, 70.0, 80.0)
    assert (power.facilities, power.facilities_attributed, power.has_owner_data) == (2, 1, True)
    assert rows["oil-and-gas-production"].has_owner_data is False


def test_a_rerun_writes_nothing_and_an_override_touches_one_row(spark, delta_table):
    def write(overrides=()):
        matches, _ = r.resolve(OWNERSHIP, COMPANIES, CHILDREN, overrides)
        upsert(spark, r.to_frame(spark, matches, r.MATCH_SCHEMA), delta_table, ["owner_key"], delete_missing=True)
        metrics = spark.sql(f"DESCRIBE HISTORY {delta_table} LIMIT 1").first()["operationMetrics"]
        return tuple(int(metrics[f"numTargetRows{k}"]) for k in ("Inserted", "Updated", "Deleted"))

    assert write()[0] == 6
    assert write() == (0, 0, 0)
    assert write([TEST_OWNER]) == (1, 0, 0)
    assert write([{**TEST_OWNER, "decision": "no_match", "company_id": None}]) == (0, 1, 0)
    assert write() == (0, 0, 1)
    assert write() == (0, 0, 0)
