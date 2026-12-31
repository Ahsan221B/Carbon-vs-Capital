"""Change data capture: every test writes rows the way they arrive in bronze."""

from datetime import datetime, timedelta

import pytest

from carboncap import cdc

SCHEMA = ("id int, name string, note string, _cdc_operation string, _cdc_lsn string, _cdc_seqval string, "
          "_cdc_commit_at timestamp, _batch_id string, _source_file string, _ingested_at timestamp")
START = datetime(2027, 1, 1)


def at(minute):
    return START + timedelta(minutes=minute)


def row(id, name, operation, lsn, seq=1, batch="b1", note=None):
    """The LSN doubles as the minute of the commit, which keeps the tests easy to read."""
    seqval = None if operation == "snapshot" else f"0x{seq:020X}"
    return (id, name, note, operation, f"0x{lsn:020X}", seqval, at(lsn), batch, "/f.parquet", at(int(batch[1:]) * 100))


def log(spark, *rows):
    return cdc.change_log(spark.createDataFrame(list(rows), SCHEMA), ["id"])


def current(spark, *rows):
    return {r.id: r.name for r in cdc.current_state(log(spark, *rows), ["id"]).where("NOT _deleted").collect()}


def history(spark, *rows):
    """(id, name, minute it starts, minute it ends or None, current) for every version."""
    versions = cdc.scd2(log(spark, *rows), ["id"], ["name"]).orderBy("id", "valid_from").collect()
    minute = lambda t: None if t.year == 9999 else int((t - START).total_seconds() / 60)
    return [(r.id, r.name, minute(r.valid_from), minute(r.valid_to), r.is_current) for r in versions]


FULL = [row(1, "a", "snapshot", 10), row(2, "b", "snapshot", 10)]


def test_full_copy_opens_one_version_per_row(spark):
    assert current(spark, *FULL) == {1: "a", 2: "b"}
    assert history(spark, *FULL) == [(1, "a", 10, None, True), (2, "b", 10, None, True)]


def test_insert(spark):
    rows = [*FULL, row(3, "c", "insert", 20, batch="b2")]
    assert current(spark, *rows) == {1: "a", 2: "b", 3: "c"}
    assert history(spark, *rows)[-1] == (3, "c", 20, None, True)


def test_update_closes_the_old_version_where_the_new_one_starts(spark):
    rows = [*FULL, row(1, "A", "update", 20, batch="b2")]
    assert current(spark, *rows)[1] == "A"
    assert history(spark, *rows)[:2] == [(1, "a", 10, 20, False), (1, "A", 20, None, True)]


def test_delete_leaves_the_current_table_and_stays_in_history(spark):
    rows = [*FULL, row(1, "a", "delete", 20, batch="b2")]
    assert current(spark, *rows) == {2: "b"}
    assert history(spark, *rows)[0] == (1, "a", 10, 20, False)


def test_several_changes_to_one_row_in_one_batch_all_become_versions(spark):
    rows = [row(3, "x", "insert", 20), row(3, "y", "update", 21), row(3, "z", "update", 22), row(3, "z", "delete", 23)]
    assert current(spark, *rows) == {}
    assert history(spark, *rows) == [(3, "x", 20, 21, False), (3, "y", 21, 22, False), (3, "z", 22, 23, False)]


def test_only_the_final_state_of_one_transaction_counts(spark):
    rows = [*FULL, row(1, "draft", "update", 20, seq=1), row(1, "final", "update", 20, seq=2)]
    assert history(spark, *rows)[:2] == [(1, "a", 10, 20, False), (1, "final", 20, None, True)]


def test_delete_and_insert_with_one_sequence_value_is_an_update(spark):
    # SQL Server writes this pair when an update changes a unique column
    rows = [*FULL, row(1, "a", "delete", 20), row(1, "A", "insert", 20)]
    assert current(spark, *rows)[1] == "A"
    assert history(spark, *rows)[:2] == [(1, "a", 10, 20, False), (1, "A", 20, None, True)]


def test_insert_again_after_delete_leaves_a_gap(spark):
    rows = [*FULL, row(1, "a", "delete", 20), row(1, "a", "insert", 30)]
    assert history(spark, *rows)[:2] == [(1, "a", 10, 20, False), (1, "a", 30, None, True)]


def test_late_change_is_placed_by_its_lsn_and_not_by_its_arrival(spark):
    on_time = [*FULL, row(1, "second", "update", 20, batch="b2"), row(1, "third", "update", 30, batch="b3")]
    late = [*FULL, row(1, "third", "update", 30, batch="b2"), row(1, "second", "update", 20, batch="b3")]
    assert history(spark, *late) == history(spark, *on_time)
    assert current(spark, *late)[1] == "third"


def test_a_file_that_lands_twice_changes_nothing(spark):
    change = row(1, "A", "update", 20, batch="b2")
    again = row(1, "A", "update", 20, batch="b3")
    assert history(spark, *FULL, change, again) == history(spark, *FULL, change)


def test_a_change_to_an_untracked_column_opens_no_version(spark):
    rows = [*FULL, row(1, "a", "update", 20, note="looked at it again")]
    assert history(spark, *rows)[0] == (1, "a", 10, None, True)


def test_second_full_copy_closes_what_is_missing_and_keeps_what_is_equal(spark):
    # This is what happens when the stored LSN is older than the retention
    rows = [*FULL, row(1, "a", "snapshot", 50, batch="b2"), row(3, "c", "snapshot", 50, batch="b2")]
    assert current(spark, *rows) == {1: "a", 3: "c"}
    assert history(spark, *rows) == [(1, "a", 10, None, True), (2, "b", 10, 50, False), (3, "c", 50, None, True)]


def test_full_copy_wins_over_changes_with_the_same_lsn(spark):
    rows = [row(1, "a", "insert", 10), row(1, "a", "snapshot", 10, batch="b2")]
    assert history(spark, *rows) == [(1, "a", 10, None, True)]


@pytest.mark.parametrize("rows", [FULL, [*FULL, row(1, "A", "update", 20), row(2, "b", "delete", 21), row(1, "B", "update", 22)]])
def test_every_key_has_at_most_one_current_version_and_no_overlap(spark, rows):
    versions = history(spark, *rows)
    for id in {v[0] for v in versions}:
        mine = [v for v in versions if v[0] == id]
        assert sum(v[4] for v in mine) <= 1
        assert all(a[3] <= b[2] for a, b in zip(mine, mine[1:]))
