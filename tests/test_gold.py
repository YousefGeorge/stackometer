"""Gold layer: window helpers (plain Python) and one end-to-end run on local Delta tables."""

from datetime import date

import pytest

pytest.importorskip("pyspark")

from stackometer import gold  # noqa: E402

AS_OF = date(2026, 12, 6)  # a Sunday


def test_windows():
    cur, prev = gold.windows(AS_OF, 7)
    assert cur == (date(2026, 11, 30), date(2026, 12, 6))
    assert prev == (date(2026, 11, 23), date(2026, 11, 29))
    assert gold.windows(AS_OF, 1) == ((AS_OF, AS_OF), (date(2026, 12, 5), date(2026, 12, 5)))
    with pytest.raises(ValueError):
        gold.windows(AS_OF, 0)


def test_first_week():
    assert gold.first_week(AS_OF, 1) == date(2026, 11, 30)
    assert gold.first_week(date(2026, 11, 30), 2) == date(2026, 11, 23)
    assert gold.first_week(AS_OF, 12) == date(2026, 9, 14)


# (id, posted_at, first_seen, extraction ok?, [(skill, category, required)])
POSTINGS = [
    ("p1", "2026-12-05", "2026-12-05", True, [("Python", "programming_language", True),
                                              ("Python", "programming_language", False),
                                              ("Kubernetes", "devops", True)]),
    ("p2", "2026-12-01", "2026-12-01", True, [("Python", "language", False)]),
    ("p3", None, "2026-11-30", True, [("Java", "programming_language", True),
                                      ("Docker", "devops", None)]),
    ("p8", "2026-12-03", "2026-12-03", True, []),            # no skills, still counts
    ("p6", "2026-12-04", "2026-12-04", False, []),           # model failed: not counted
    ("p4", "2026-11-25", "2026-11-25", True, [("Python", "programming_language", True),
                                              ("Java", "programming_language", True)]),
    ("p5", "2026-11-24", "2026-11-24", True, [("Kubernetes", "devops", True)]),
    ("p7", "2026-11-01", "2026-11-01", True, [("Go", "programming_language", True)]),
]


@pytest.fixture
def tables(request, tmp_path):
    from conftest import require_local_spark

    require_local_spark()
    spark = request.getfixturevalue("spark")
    from pyspark.sql import functions as F

    t = {k: f"delta.`{tmp_path / k}`" for k in ("bronze", "extractions", "skills")}
    bronze = spark.createDataFrame(
        [("arbeitsagentur", i, posted, seen) for i, posted, seen, _, _ in POSTINGS],
        "source STRING, id STRING, posted_at STRING, first_seen STRING",
    ).select("source", "id", F.to_date("posted_at").alias("posted_at"),
             F.to_timestamp("first_seen").alias("first_seen"))
    extractions = spark.createDataFrame(
        [("arbeitsagentur", i, '{"skills": []}' if ok else None, None if ok else "boom")
         for i, _, _, ok, _ in POSTINGS],
        "source STRING, id STRING, response STRING, error STRING",
    )
    skills = spark.createDataFrame(
        [("arbeitsagentur", i, *s) for i, _, _, _, sk in POSTINGS for s in sk],
        "source STRING, id STRING, skill STRING, category STRING, required BOOLEAN",
    )
    for name, df in (("bronze", bronze), ("extractions", extractions), ("skills", skills)):
        gold.save(spark, df, t[name])
    return spark, t


def test_demand_and_weekly(tables):
    spark, t = tables
    skill_df, category_df = gold.demand(spark, t["bronze"], t["extractions"], t["skills"],
                                        AS_OF, window_days=7)

    got = {r.skill: r for r in skill_df.collect()}
    assert set(got) == {"Python", "Kubernetes", "Java", "Docker"}  # Go is outside both windows
    py = got["Python"]
    # current window: p1, p2, p3, p8 (p6 failed); previous: p4, p5
    assert (py.rank, py.category, py.postings, py.total_postings) == (1, "programming_language", 2, 4)
    assert (py.share_pct, py.required_pct, py.share_prev_pct, py.trend) == (50.0, 50.0, 50.0, "stable")
    assert (got["Kubernetes"].share_pct, got["Kubernetes"].change_pp, got["Kubernetes"].trend) == \
        (25.0, -25.0, "falling")
    assert (got["Java"].required_pct, got["Java"].trend) == (100.0, "falling")
    assert (got["Docker"].rank, got["Docker"].required_pct, got["Docker"].trend) == (2, 100.0, "new")

    cats = {r.category: r for r in category_df.collect()}
    assert set(cats) == {"programming_language", "devops"}
    lang, ops = cats["programming_language"], cats["devops"]
    assert (lang.postings, lang.share_pct, lang.postings_prev, lang.trend) == (3, 75.0, 1, "rising")
    assert lang.top_skills == ["Python", "Java"]
    assert (ops.postings, ops.share_pct, ops.trend, ops.top_skills) == (2, 50.0, "stable",
                                                                       ["Docker", "Kubernetes"])

    weekly = {(r.week_start, r.skill): r for r in
              gold.skill_weekly(spark, t["bronze"], t["extractions"], t["skills"], AS_OF, weeks=2).collect()}
    assert {w for w, _ in weekly} == {date(2026, 11, 23), date(2026, 11, 30)}
    py = weekly[(date(2026, 11, 30), "Python")]
    assert (py.postings, py.total_postings, py.share_pct, py.complete_week) == (2, 4, 50.0, True)
    assert weekly[(date(2026, 11, 23), "Kubernetes")].share_pct == 50.0


def test_no_previous_data_means_no_trend(tables):
    spark, t = tables
    skill_df, _ = gold.demand(spark, t["bronze"], t["extractions"], t["skills"],
                              date(2026, 11, 2), window_days=7)
    assert [(r.skill, r.postings, r.trend) for r in skill_df.collect()] == [("Go", 1, None)]
