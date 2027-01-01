"""Reruns and partial runs of gold on real Delta tables (FR17)."""

import pytest

from carboncap.delta import current_version, upsert
from carboncap.incremental import Feed, combine, only, replace_part


def test_combine():
    assert combine({1}, {2}, set()) == {1, 2}
    assert combine({1}, None) is None
    assert combine(set(), set()) == set()


def test_only_keeps_the_given_keys(spark):
    df = spark.createDataFrame([(1, "a"), (2, "b"), (3, "c")], "id bigint, name string")
    assert {r.name for r in only(df, "id", {1, 3, 9}).collect()} == {"a", "c"}
    assert only(df, "id", None).count() == 3 and only(df, "id", set()).count() == 0


@pytest.fixture
def tables(spark, delta_table):
    names = {n: f"gold_{n}_test" for n in ("source", "target", "progress")}
    for name in names.values():
        spark.sql(f"DROP TABLE IF EXISTS {name}")
    yield names
    for name in names.values():
        spark.sql(f"DROP TABLE IF EXISTS {name}")


def plants(spark, *rows):
    return spark.createDataFrame(list(rows), "plant bigint, owner int, tonnes double")


def last_merge(spark, table):
    metrics = spark.sql(f"DESCRIBE HISTORY {table} LIMIT 1").first()["operationMetrics"]
    return tuple(int(metrics[f"numTargetRows{kind}"]) for kind in ("Inserted", "Updated", "Deleted"))


def run(spark, t):
    """One small gold run: read what changed, calculate it, write it, remember it."""
    feed = Feed(spark, t["progress"], [t["target"]])
    changed = feed.changed(t["source"], "plant")
    if changed != set():
        replace_part(spark, only(spark.table(t["source"]), "plant", changed).select("plant", "owner", "tonnes"), t["target"], ["plant", "owner"], "plant", changed)
    feed.done()
    return changed


def content(spark, name):
    return {(r.plant, r.owner): r.tonnes for r in spark.table(name).collect()}


def test_only_changed_plants_are_calculated(spark, tables):
    upsert(spark, plants(spark, (1, 1, 10.0), (1, 2, 5.0), (2, 1, 7.0), (3, 1, 1.0)), tables["source"], ["plant", "owner"], delete_missing=True)
    assert run(spark, tables) is None  # the first run knows nothing, so it takes everything
    assert run(spark, tables) == set()  # and a rerun has nothing to do
    version = current_version(spark, tables["target"])

    # Plant 1 loses an owner, plant 2 changes, plant 3 stays
    upsert(spark, plants(spark, (1, 1, 15.0), (2, 1, 8.0), (3, 1, 1.0)), tables["source"], ["plant", "owner"], delete_missing=True)
    assert run(spark, tables) == {1, 2}
    assert content(spark, tables["target"]) == {(1, 1): 15.0, (2, 1): 8.0, (3, 1): 1.0}
    assert last_merge(spark, tables["target"]) == (0, 2, 1)
    assert current_version(spark, tables["target"]) == version + 1


def test_plant_that_disappears_leaves_gold(spark, tables):
    upsert(spark, plants(spark, (1, 1, 10.0), (2, 1, 7.0)), tables["source"], ["plant", "owner"])
    run(spark, tables)
    spark.sql(f"DELETE FROM {tables['source']} WHERE plant = 2")
    assert run(spark, tables) == {2}
    assert content(spark, tables["target"]) == {(1, 1): 10.0}


def test_full_run_on_the_same_data_changes_nothing(spark, tables):
    upsert(spark, plants(spark, (1, 1, 10.0), (2, 1, 7.0)), tables["source"], ["plant", "owner"])
    run(spark, tables)
    spark.sql(f"DROP TABLE {tables['progress']}")
    assert run(spark, tables) is None
    assert last_merge(spark, tables["target"]) == (0, 0, 0)


def test_failed_run_is_done_again(spark, tables):
    upsert(spark, plants(spark, (1, 1, 10.0)), tables["source"], ["plant", "owner"])
    run(spark, tables)
    upsert(spark, plants(spark, (1, 1, 11.0)), tables["source"], ["plant", "owner"])
    assert Feed(spark, tables["progress"], [tables["target"]]).changed(tables["source"], "plant") == {1}  # stops before done()
    assert run(spark, tables) == {1}
    assert content(spark, tables["target"]) == {(1, 1): 11.0}


def test_dropped_target_is_built_again_in_full(spark, tables):
    upsert(spark, plants(spark, (1, 1, 10.0), (2, 1, 7.0)), tables["source"], ["plant", "owner"])
    run(spark, tables)
    spark.sql(f"DROP TABLE {tables['target']}")
    assert run(spark, tables) is None
    assert len(content(spark, tables["target"])) == 2
