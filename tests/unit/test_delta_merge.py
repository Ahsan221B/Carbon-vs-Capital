"""The MERGE itself, on real Delta tables."""

from carboncap.delta import apply_changes, current_version, upsert


def changes(spark, *rows):
    return spark.createDataFrame(list(rows), "id int, name string, _deleted boolean")


def last_merge(spark, table):
    metrics = spark.sql(f"DESCRIBE HISTORY {table} LIMIT 1").first()["operationMetrics"]
    return tuple(int(metrics[f"numTargetRows{kind}"]) for kind in ("Inserted", "Updated", "Deleted"))


def content(spark, table):
    return {r.id: r.name for r in spark.table(table).collect()}


def test_insert_update_and_delete_in_one_merge(spark, delta_table):
    apply_changes(spark, changes(spark, (1, "a", False), (2, "b", False)), delta_table, ["id"])
    apply_changes(spark, changes(spark, (1, "A", False), (2, "b", True), (3, "c", False)), delta_table, ["id"])
    assert content(spark, delta_table) == {1: "A", 3: "c"}
    assert last_merge(spark, delta_table) == (1, 1, 1)
    assert "_deleted" not in spark.table(delta_table).columns


def test_rerun_changes_zero_rows(spark, delta_table):
    batch = changes(spark, (1, "a", False), (2, "b", True))
    apply_changes(spark, batch, delta_table, ["id"])
    apply_changes(spark, batch, delta_table, ["id"])
    assert content(spark, delta_table) == {1: "a"}
    assert last_merge(spark, delta_table) == (0, 0, 0)


def test_delete_of_an_unknown_row_is_ignored(spark, delta_table):
    apply_changes(spark, changes(spark, (9, "never seen", True)), delta_table, ["id"])
    assert content(spark, delta_table) == {}


def test_change_feed_shows_only_what_changed(spark, delta_table):
    rows = lambda *r: spark.createDataFrame(list(r), "id int, name string")
    upsert(spark, rows((1, "a"), (2, "b")), delta_table, ["id"], delete_missing=True)
    before = current_version(spark, delta_table)
    upsert(spark, rows((1, "a"), (3, "c")), delta_table, ["id"], delete_missing=True)
    feed = spark.read.option("readChangeFeed", "true").option("startingVersion", before + 1).table(delta_table)
    assert sorted((r.id, r._change_type) for r in feed.collect()) == [(2, "delete"), (3, "insert")]
