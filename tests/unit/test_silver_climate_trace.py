from datetime import date

from carboncap import silver as s
from carboncap.quality import check, split

COLUMNS = ["source_id", "source_name", "source_type", "iso3_country", "sector", "subsector", "start_time", "lat", "lon",
           "geometry_ref", "gas", "emissions_quantity", "temporal_granularity", "activity", "activity_units", "capacity",
           "capacity_units", "_batch_id", "_source_file", "_ingested_at"]


def emission(spark, *rows):
    base = dict(source_id="1", source_name="Plant A", source_type="gas", iso3_country="USA", sector="power",
                subsector="electricity-generation", start_time="2024-01-01 00:00:00", lat="40", lon="-80", geometry_ref=None,
                gas="co2e_100yr", emissions_quantity="100", temporal_granularity="month", activity="5", activity_units="MWh",
                capacity="", capacity_units="", _batch_id="b1", _source_file="/x/electricity-generation_emissions_sources_v5_10_0.csv",
                _ingested_at="2026-01-01")
    schema = ", ".join(f"`{c}` string" for c in COLUMNS)
    return spark.createDataFrame([[{**base, **r}[c] for c in COLUMNS] for r in rows], schema)


def test_text_becomes_typed_and_release_comes_from_the_file_name(spark):
    row = s.emissions_monthly(emission(spark, {})).first()
    assert (row.source_id, row.month_start, row.emissions_tco2e, row.ct_release) == (1, date(2024, 1, 1), 100.0, "5.10.0")
    assert row.capacity is None and row.capacity_units is None


def test_newest_file_wins_for_the_same_facility_and_month(spark):
    out = s.emissions_monthly(emission(spark, {}, {"emissions_quantity": "120", "_ingested_at": "2026-02-01"})).collect()
    assert [r.emissions_tco2e for r in out] == [120.0]


def test_other_gases_and_annual_rows_are_ignored(spark):
    assert s.emissions_monthly(emission(spark, {"gas": "co2"}, {"temporal_granularity": "annual"})).count() == 0


def test_bad_emissions_are_quarantined_with_a_reason(spark):
    df = s.emissions_monthly(emission(spark, {}, {"source_id": "2", "emissions_quantity": "-5"},
                                      {"source_id": "3", "emissions_quantity": "abc"}, {"source_id": "4", "subsector": "rice-cultivation"}))
    good, bad = split(check(df, s.emissions_rules()))
    assert [r.source_id for r in good.collect()] == [1]
    assert {r.source_id: r._dq_errors for r in bad.collect()} == {
        2: ["emissions_not_negative"], 3: ["emissions_present", "emissions_not_negative"], 4: ["subsector_in_scope"]}


def ownership(spark, **changes):
    base = dict(source_id="1", source_subsector="cement", parent_name=" Con  Ed ", parent_entity_id="E1", parent_entity_type="legal entity",
                parent_lei="5493006PATL0IAK3G383", parent_permid="5035905366", parent_headquarter_country="USA", overall_share_percent="100",
                ownership_path="Con Ed -> Plant [100%]", immediate_source_owner="Con Ed", _batch_id="b1", _source_file="/x_v5_10_0.csv", _ingested_at="2026-01-01")
    row = {**base, **changes}
    return spark.createDataFrame([list(row.values())], ", ".join(f"`{c}` string" for c in row))


def facilities(spark, *ids):
    return spark.createDataFrame([(i,) for i in ids], "source_id bigint")


def test_placeholder_words_are_not_identifiers(spark):
    for word in ("not found", "not applicable", ""):
        row = s.facility_ownership(ownership(spark, parent_lei=word, parent_permid=word), facilities(spark, 1)).first()
        assert row.owner_lei is None and row.owner_permid is None


def test_valid_identifiers_and_names_are_kept(spark):
    row = s.facility_ownership(ownership(spark), facilities(spark, 1)).first()
    assert (row.owner_name, row.owner_lei, row.owner_permid, row.chain_links) == ("Con Ed", "5493006PATL0IAK3G383", "5035905366", 1)


def test_ownership_of_an_unknown_facility_is_an_orphan(spark):
    _, bad = split(check(s.facility_ownership(ownership(spark), facilities(spark, 99)), s.ownership_rules()))
    assert bad.first()._dq_errors == ["facility_exists"]


def test_unknown_share_stays_unknown_and_only_warns(spark):
    good, _ = split(check(s.facility_ownership(ownership(spark, overall_share_percent=None), facilities(spark, 1)), s.ownership_rules()))
    row = good.first()
    assert row.share_pct is None and row._dq_warnings == ["share_known"]


def test_facilities_are_compared_with_the_country_total(spark):
    emissions = spark.createDataFrame([("cement", date(2024, m, 1), 10.0, m) for m in range(1, 13)], "subsector string, month_start date, emissions_tco2e double, source_id bigint")
    country = spark.createDataFrame([("USA", "cement", 2024, 100.0)], "iso3_country string, subsector string, year int, emissions_tco2e double")
    row = s.facility_vs_country(emissions, country).first()
    assert round(row.gap_pct) == 20 and row.within_tolerance is False
