"""Runs the real MERGE on a local Delta table. Skipped if pyspark/delta-spark aren't installed."""

import json

import pytest

from conftest import require_local_spark

require_local_spark()

from stackometer import bronze  # noqa: E402


def row(id_, fetched_at, **kw):
    base = dict(source="arbeitsagentur", id=id_, url=f"https://x/{id_}", title="Dev", description="Python",
                city="Berlin", region="Berlin", posted_at="2026-12-04", fetched_at=fetched_at)
    return {**base, **kw}


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return str(path)


def test_merge_upserts_and_tracks_first_last_seen(spark, tmp_path):
    table = f"delta.`{tmp_path / 'bronze'}`"
    day1 = write(tmp_path / "landing/arbeitsagentur/2026-12-04.jsonl", [
        row("a", "2026-12-04T05:00:00+00:00"),
        row("b", "2026-12-04T05:00:00+00:00"),
        row("b", "2026-12-04T05:30:00+00:00", title="Dev v2"),  # duplicate in one batch: newest wins
    ])
    bronze.ingest(spark, [day1], table)

    day2 = write(tmp_path / "landing/arbeitsagentur/2026-12-05.jsonl", [
        row("a", "2026-12-05T05:00:00+00:00", title="Senior Dev", description=None),
        row("c", "2026-12-05T05:00:00+00:00"),
    ])
    bronze.ingest(spark, [day2], table)

    rows = {r["id"]: r for r in spark.table(table).collect()}
    assert sorted(rows) == ["a", "b", "c"]
    a = rows["a"]
    assert a["title"] == "Senior Dev"
    assert a["description"] == "Python"  # kept when the new fetch has none
    assert str(a["first_seen"]).startswith("2026-12-04")
    assert str(a["last_seen"]).startswith("2026-12-05")
    assert rows["b"]["title"] == "Dev v2"
    assert a["region"] == "Berlin"

    # Re-loading the same file changes nothing.
    bronze.ingest(spark, [day2], table)
    assert spark.table(table).count() == 3
