"""Gold layer: which skills are in demand right now, and which way they are moving.

Three tables, all rebuilt from bronze + silver on every run (they are small):

* ``skill_demand``: one row per skill for the last ``window_days`` days: in how many postings
  it appears, its share of all postings, and the change against the window before (trend).
* ``category_demand``: the same per category (a posting counts once per category), with the
  top skills of each category.
* ``skill_weekly``: postings and share per skill and calendar week, for trend charts.

A posting counts on the day it was published (``posted_at``, falling back to the day we
first saw it). The daily fetch only asks for postings published in the last day, so
``last_seen`` does not tell us whether a posting is still online. Only postings that silver
extracted successfully count, so the shares are not skewed by postings still waiting for
the model.
"""

from __future__ import annotations

from datetime import date, timedelta

from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F

DEFAULT_WINDOW_DAYS = 30
DEFAULT_WEEKS = 12
# A skill whose share moved by at least this many percentage points is rising/falling.
DEFAULT_MIN_CHANGE_PP = 1.0


def windows(as_of: date, window_days: int) -> tuple[tuple[date, date], tuple[date, date]]:
    """(current, previous) windows as inclusive (start, end) dates; current ends on ``as_of``."""
    if window_days < 1:
        raise ValueError("window_days must be at least 1")
    cur_start = as_of - timedelta(days=window_days - 1)
    prev_end = cur_start - timedelta(days=1)
    return (cur_start, as_of), (prev_end - timedelta(days=window_days - 1), prev_end)


def first_week(as_of: date, weeks: int) -> date:
    """Monday of the oldest of the ``weeks`` calendar weeks that end with the week of ``as_of``."""
    if weeks < 1:
        raise ValueError("weeks must be at least 1")
    return as_of - timedelta(days=as_of.weekday()) - timedelta(weeks=weeks - 1)


def dated_postings(spark: SparkSession, bronze: str, extractions: str) -> DataFrame:
    """(source, id, day) for every posting silver extracted successfully."""
    ok = (spark.table(extractions)
          .where(F.col("error").isNull() & F.col("response").isNotNull())
          .select("source", "id"))
    return (spark.table(bronze).join(ok, ["source", "id"])
            .select("source", "id", F.coalesce("posted_at", F.to_date("first_seen")).alias("day"))
            .where(F.col("day").isNotNull()))


def posting_skills(spark: SparkSession, skills: str) -> DataFrame:
    """One row per (posting, skill), with one category per skill.

    The model can give the same skill twice (two raw names) or, for skills missing from the
    alias list, different categories in different postings. The most common category wins.
    """
    df = spark.table(skills)
    category = df.groupBy("skill").agg(F.mode("category").alias("category"))
    return (df.groupBy("source", "id", "skill")
            .agg(F.max(F.coalesce("required", F.lit(True))).alias("required"))
            .join(category, "skill"))


def _pct(part: Column, total: int) -> Column:
    return F.round(100.0 * part / F.lit(max(total, 1)), 1)


def trend_column(postings_prev: Column, change_pp: Column, prev_total: int,
                 min_change_pp: float = DEFAULT_MIN_CHANGE_PP) -> Column:
    """'new', 'rising', 'falling' or 'stable'; NULL if the previous window has no postings."""
    if prev_total == 0:
        return F.lit(None).cast("string")
    return (F.when(postings_prev == 0, "new")
            .when(change_pp >= min_change_pp, "rising")
            .when(change_pp <= -min_change_pp, "falling")
            .otherwise("stable"))


def demand(spark: SparkSession, bronze: str, extractions: str, skills: str, as_of: date,
           window_days: int = DEFAULT_WINDOW_DAYS,
           min_change_pp: float = DEFAULT_MIN_CHANGE_PP) -> tuple[DataFrame, DataFrame]:
    """``(skill_demand, category_demand)`` for the window ending on ``as_of``."""
    (cur_start, cur_end), (prev_start, prev_end) = windows(as_of, window_days)
    day = F.col("day")
    postings = (dated_postings(spark, bronze, extractions)
                .withColumn("period", F.when(day.between(cur_start, cur_end), "cur")
                                       .when(day.between(prev_start, prev_end), "prev"))
                .where(F.col("period").isNotNull()))
    totals = postings.agg(F.count_if(F.col("period") == "cur").alias("cur"),
                          F.count_if(F.col("period") == "prev").alias("prev")).first()
    cur_total, prev_total = totals.cur or 0, totals.prev or 0

    rows = postings.join(posting_skills(spark, skills), ["source", "id"])
    is_cur, is_prev = F.col("period") == "cur", F.col("period") == "prev"
    header = [F.lit(as_of).alias("as_of"), F.lit(window_days).alias("window_days")]

    def measures(key: list[str]) -> DataFrame:
        # A posting counts once per key, e.g. once per category even if it lists 5 databases.
        per_posting = (rows.groupBy("source", "id", "period", *key)
                       .agg(F.max("required").alias("required")))
        return (per_posting.groupBy(*key)
                .agg(F.count_if(is_cur).alias("postings"),
                     F.count_if(is_cur & F.col("required")).alias("required_in"),
                     F.count_if(is_prev).alias("postings_prev"))
                .where(F.col("postings") > 0)
                .withColumn("share_pct", _pct(F.col("postings"), cur_total))
                .withColumn("required_pct",
                            F.round(100.0 * F.col("required_in") / F.col("postings"), 1))
                .withColumn("share_prev_pct", _pct(F.col("postings_prev"), prev_total))
                .withColumn("change_pp", F.round(F.col("share_pct") - F.col("share_prev_pct"), 1))
                .withColumn("trend", trend_column(F.col("postings_prev"), F.col("change_pp"),
                                                  prev_total, min_change_pp))
                .withColumn("total_postings", F.lit(cur_total)))

    tail = ["postings", "share_pct", "required_pct", "postings_prev", "share_prev_pct",
            "change_pp", "trend", "total_postings"]
    skill_df = (measures(["skill", "category"])
                .withColumn("rank", F.rank().over(_by_postings()))
                .select(*header, "rank", "skill", "category", *tail))
    top_skills = (skill_df.groupBy("category")
                  .agg(F.sort_array(F.collect_list(F.struct("rank", "skill"))).alias("_s"))
                  .select("category", F.transform(F.slice("_s", 1, 5), lambda s: s["skill"])
                          .alias("top_skills")))
    category_df = (measures(["category"])
                   .withColumn("rank", F.rank().over(_by_postings()))
                   .join(top_skills, "category")
                   .select(*header, "rank", "category", *tail, "top_skills"))
    return skill_df, category_df


def _by_postings() -> Window:
    return Window.orderBy(F.col("postings").desc())


def skill_weekly(spark: SparkSession, bronze: str, extractions: str, skills: str, as_of: date,
                 weeks: int = DEFAULT_WEEKS) -> DataFrame:
    """Postings and share per skill and calendar week (weeks start on Monday)."""
    postings = (dated_postings(spark, bronze, extractions)
                .where(F.col("day").between(first_week(as_of, weeks), as_of))
                .withColumn("week_start", F.date_trunc("week", "day").cast("date")))
    totals = postings.groupBy("week_start").agg(F.count("*").alias("total_postings"))
    return (postings.join(posting_skills(spark, skills), ["source", "id"])
            .groupBy("week_start", "skill", "category")
            .agg(F.count("*").alias("postings"))
            .join(totals, "week_start")
            .select("week_start", "skill", "category", "postings", "total_postings",
                    F.round(100.0 * F.col("postings") / F.col("total_postings"), 1).alias("share_pct"),
                    (F.date_add("week_start", 6) <= F.lit(as_of)).alias("complete_week")))


def save(spark: SparkSession, df: DataFrame, table: str) -> None:
    """Replace ``table`` with ``df`` (a name or delta.`path`)."""
    view = "gold_" + "".join(c if c.isalnum() else "_" for c in table)
    df.createOrReplaceTempView(view)
    spark.sql(f"CREATE OR REPLACE TABLE {table} USING DELTA AS SELECT * FROM {view}")
