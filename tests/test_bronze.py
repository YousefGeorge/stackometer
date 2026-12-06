"""Runs the real MERGE on a local Delta table. Skipped if pyspark/delta-spark aren't installed."""

import json
import os
import re
import shutil
import subprocess

import pytest

pytest.importorskip("pyspark")
pytest.importorskip("delta")


def _java_major() -> int | None:
    """Major version of the java that Spark will use, or None if there is none."""
    home = os.environ.get("JAVA_HOME")
    java = os.path.join(home, "bin", "java") if home else shutil.which("java")
    if not java or not os.path.exists(java) and not shutil.which(java):
        return None
    try:
        out = subprocess.run([java, "-version"], capture_output=True, text=True, timeout=30).stderr
    except OSError:
        return None
    m = re.search(r'version "(\d+)(?:\.(\d+))?', out)
    if not m:
        return None
    major = int(m.group(1))
    return int(m.group(2)) if major == 1 else major  # "1.8" -> 8


_JAVA = _java_major()
if _JAVA is None or _JAVA < 17:
    pytest.skip(
        f"Spark 4 needs Java 17 or 21 (found: {_JAVA or 'none'}). "
        "Install one, e.g. `sudo apt install openjdk-21-jre-headless`, then re-run.",
        allow_module_level=True,
    )

from stackometer import bronze  # noqa: E402
from stackometer.bronze_local import build_spark  # noqa: E402


def row(id_, fetched_at, **kw):
    base = dict(source="arbeitsagentur", id=id_, url=f"https://x/{id_}", title="Dev", description="Python",
                city="Berlin", posted_at="2026-12-04", fetched_at=fetched_at)
    return {**base, **kw}


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return str(path)


@pytest.fixture(scope="module")
def spark():
    s = build_spark()
    s.sparkContext.setLogLevel("ERROR")
    yield s
    s.stop()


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

    # Re-loading the same file changes nothing.
    bronze.ingest(spark, [day2], table)
    assert spark.table(table).count() == 3
