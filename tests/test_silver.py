"""Runs the silver pipeline on local Delta tables with a fake model instead of ai_query."""

import json

import pytest

from conftest import require_local_spark

require_local_spark()

from pyspark.sql import functions as F  # noqa: E402

from stackometer import bronze, silver  # noqa: E402
from stackometer.skills import build_prompt  # noqa: E402

FAKE_RESPONSES = {
    "a": json.dumps({"skills": [{"name": "k8s", "category": "devops", "required": True},
                                {"name": "Python 3", "category": "programming_language", "required": False}]}),
    "b": json.dumps({"skills": [{"name": "Kubernetes", "category": "devops", "required": True}]}),
}


def fake_query():
    """Stands in for ai_query: answers from FAKE_RESPONSES, errors for unknown ids."""
    cases = F.create_map(*[x for k, v in FAKE_RESPONSES.items() for x in (F.lit(k), F.lit(v))])
    result = cases[F.col("id")]
    return F.struct(result.alias("result"),
                    F.when(result.isNull(), F.lit("endpoint error")).alias("errorMessage"))


@pytest.fixture
def tables(spark, tmp_path):
    names = {k: f"delta.`{tmp_path / k}`" for k in ("bronze", "extractions", "skills", "staging")}
    bronze.ensure_table(spark, names["bronze"])
    silver.ensure_tables(spark, names["extractions"], names["skills"])
    return names


def add_bronze(spark, table, rows):
    df = spark.createDataFrame(
        [(r["id"], r.get("title"), r.get("description"), r.get("posted_at", "2026-12-05")) for r in rows],
        "id STRING, title STRING, description STRING, posted_at STRING",
    ).select(
        F.lit("arbeitsagentur").alias("source"), "id", F.lit(None).cast("string").alias("url"),
        "title", "description", F.lit(None).cast("string").alias("city"),
        F.to_date("posted_at").alias("posted_at"),
        F.current_timestamp().alias("fetched_at"),
    )
    bronze.merge_into(spark, df, table)


def run(spark, t, limit=None):
    pending = silver.pending_postings(spark, t["bronze"], t["extractions"], limit=limit)
    batch = silver.run_extraction(pending, "fake-endpoint", query=fake_query())
    silver.save_extractions(spark, batch, t["staging"], t["extractions"])
    silver.rebuild_skills(spark, t["extractions"], t["skills"])


def pending_ids(spark, t):
    return sorted(r.id for r in silver.pending_postings(spark, t["bronze"], t["extractions"]).collect())


def test_prompt_column_matches_python_prompt(spark):
    df = spark.createDataFrame([("Dev", "x" * 7000), (None, None)], "title STRING, description STRING")
    got = [r.p for r in df.select(silver.prompt_column().alias("p")).collect()]
    assert got == [build_prompt("Dev", "x" * 7000), build_prompt(None, None)]


def test_incremental_extraction_and_skills(spark, tables):
    t = tables
    add_bronze(spark, t["bronze"], [
        {"id": "a", "title": "Dev", "description": "Kubernetes, Python"},
        {"id": "b", "title": "Ops", "description": "K8s", "posted_at": "2026-12-01"},
        {"id": "c", "title": "Broken", "description": "model fails on this one"},
    ])
    assert pending_ids(spark, t) == ["a", "b", "c"]

    # limit takes the newest postings first
    run(spark, t, limit=1)
    assert pending_ids(spark, t) == ["b", "c"]

    run(spark, t)
    ext = {r.id: r for r in spark.table(t["extractions"]).collect()}
    assert ext["c"].error == "endpoint error" and ext["c"].response is None
    assert ext["a"].model == "fake-endpoint" and ext["a"].prompt_version == silver.PROMPT_VERSION
    # failed postings are retried, done ones are not
    assert pending_ids(spark, t) == ["c"]

    skills = sorted((r.id, r.skill, r.category, r.required) for r in spark.table(t["skills"]).collect())
    assert skills == [
        ("a", "Kubernetes", "devops", True),
        ("a", "Python", "programming_language", False),
        ("b", "Kubernetes", "devops", True),
    ]

    top = silver.summary(spark, t["extractions"], t["skills"]).collect()
    assert (top[0].skill, top[0].postings, top[0].pct_of_postings) == ("Kubernetes", 2, 100.0)

    # a changed description makes the posting pending again; an unchanged re-fetch doesn't
    add_bronze(spark, t["bronze"], [
        {"id": "a", "title": "Dev", "description": "Kubernetes, Python, Go"},
        {"id": "b", "title": "Ops", "description": "K8s", "posted_at": "2026-12-01"},
    ])
    assert pending_ids(spark, t) == ["a", "c"]


def test_prompt_version_bump_requeues(spark, tables):
    t = tables
    add_bronze(spark, t["bronze"], [{"id": "a", "title": "Dev", "description": "Python"}])
    run(spark, t)
    assert silver.pending_postings(spark, t["bronze"], t["extractions"]).count() == 0
    newer = silver.pending_postings(spark, t["bronze"], t["extractions"],
                                    prompt_version=silver.PROMPT_VERSION + 1)
    assert [r.id for r in newer.collect()] == ["a"]
