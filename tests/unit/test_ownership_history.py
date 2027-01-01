"""Ownership history comes from the Delta change feed, one package of Climate TRACE at a time."""

from datetime import datetime

from carboncap import cdc
from carboncap import silver as s
from carboncap.delta import upsert
from carboncap.history import history_from_feed

BASE = "source_id bigint, parent_entity_id string, ownership_path string, share_pct double, ct_release string, _ingested_at timestamp"
FEED = BASE + ", _change_type string, _commit_version bigint, _commit_timestamp timestamp"
KEYS, TRACKED = s.OWNERSHIP_KEYS, ["share_pct"]
JAN, FEB, MAR = datetime(2027, 1, 1), datetime(2027, 2, 1), datetime(2027, 3, 1)


def link(share, release="5.10.0", when=JAN, owner="E1"):
    return (7, owner, f"Con Ed [{share}%] -> Plant", share, release, when)


def seed(spark, *rows):
    return cdc.scd2(cdc.log_from_table(s.ownership_link(spark.createDataFrame(list(rows), BASE)), 3), KEYS, TRACKED)


def feed(spark, history, *rows):
    changes = s.ownership_link(spark.createDataFrame(list(rows), FEED))
    return cdc.scd2(cdc.log_from_change_feed(changes, history, KEYS), KEYS, TRACKED)


def simple(df):
    return [(r.share_pct, r.valid_from, None if r.is_current else r.valid_to) for r in df.orderBy("parent_entity_id", "valid_from").collect()]


def test_the_route_ignores_percentages(spark):
    rows = s.ownership_link(spark.createDataFrame([link(51.0), link(49.5)], BASE)).select("ownership_route").distinct().collect()
    assert [r.ownership_route for r in rows] == ["Con Ed -> Plant"]


def test_history_starts_when_the_row_was_loaded(spark):
    assert simple(seed(spark, link(100.0))) == [(100.0, JAN, None)]


def test_a_changed_share_closes_one_version_and_opens_the_next(spark):
    changes = [(*link(100.0), "delete", 4, FEB), (*link(60.0, "5.12.0", FEB), "insert", 4, FEB)]
    assert simple(feed(spark, seed(spark, link(100.0)), *changes)) == [(100.0, JAN, FEB), (60.0, FEB, None)]


def test_a_new_release_with_the_same_share_opens_nothing(spark):
    changes = [(*link(100.0), "update_preimage", 4, FEB), (*link(100.0, "5.12.0", FEB), "update_postimage", 4, FEB)]
    out = feed(spark, seed(spark, link(100.0)), *changes)
    assert simple(out) == [(100.0, JAN, None)]
    assert out.first().ct_release == "5.10.0"


def test_a_link_that_ends_is_closed(spark):
    out = feed(spark, seed(spark, link(100.0)), (*link(100.0), "delete", 4, FEB))
    assert simple(out) == [(100.0, JAN, FEB)]
    assert out.first().closed_by == "delete"


def test_two_versions_in_one_read_and_reading_them_again(spark):
    first = [(*link(100.0), "delete", 4, FEB), (*link(60.0, when=FEB), "insert", 4, FEB)]
    second = [(*link(60.0, when=FEB), "delete", 5, MAR), (*link(40.0, when=MAR), "insert", 5, MAR)]
    done = feed(spark, seed(spark, link(100.0)), *first, *second)
    assert simple(done) == [(100.0, JAN, FEB), (60.0, FEB, MAR), (40.0, MAR, None)]
    # Reading the same feed again rebuilds versions that already exist, with the same keys and dates
    again = feed(spark, done, *first, *second)
    known = {(r.version_key, r.valid_from, r.valid_to) for r in done.collect()}
    assert {(r.version_key, r.valid_from, r.valid_to) for r in again.collect()} <= known


def test_only_the_newest_package_counts(spark):
    rows = spark.createDataFrame([(1, "old", "2026-01-01"), (2, "old", "2026-01-01"), (1, "new", "2026-02-01")], "id int, _batch_id string, _ingested_at string")
    assert [r.id for r in s.newest_batch(rows).collect()] == [1]


def test_whole_path_on_a_real_change_feed(spark, delta_table):
    history, progress = f"{delta_table}_history", f"{delta_table}_progress"
    for name in (history, progress):
        spark.sql(f"DROP TABLE IF EXISTS {name}")

    def package(*rows):
        df = spark.createDataFrame(list(rows), BASE).withColumn("ownership_key", s.F.sha2(s.F.concat_ws("|", "source_id", "parent_entity_id", "ownership_path"), 256))
        upsert(spark, df, delta_table, ["ownership_key"], delete_missing=True)
        history_from_feed(spark, delta_table, history, progress, KEYS, TRACKED, s.ownership_link)
        return [(r.parent_entity_id, r.share_pct, r.is_current) for r in spark.table(history).orderBy("parent_entity_id", "valid_from").collect()]

    try:
        first = [link(60.0, owner="E1"), link(40.0, owner="E2")]
        assert package(*first) == [("E1", 60.0, True), ("E2", 40.0, True)]
        # E1 sells a part, E2 leaves and E3 arrives
        second = [link(50.0, "5.12.0", FEB, "E1"), link(50.0, "5.12.0", FEB, "E3")]
        expected = [("E1", 60.0, False), ("E1", 50.0, True), ("E2", 40.0, False), ("E3", 50.0, True)]
        assert package(*second) == expected
        assert package(*second) == expected
        # Closed versions exist only in the history, so losing the progress must not cost me any
        spark.sql(f"DELETE FROM {progress}")
        assert package(*second) == expected
    finally:
        for name in (history, progress):
            spark.sql(f"DROP TABLE IF EXISTS {name}")
