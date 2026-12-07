"""Silver layer: LLM skill extraction from bronze postings.

Two tables:

* ``posting_extractions``: one row per posting with the raw model response, the hash of the
  text it was made from, and any error. This is the expensive part (one ai_query call per
  posting), so a posting is only sent again when its title/description changed or the last
  call failed.
* ``posting_skills``: one row per (posting, skill), rebuilt from ``posting_extractions`` on
  every run. Rebuilding is cheap (no model calls), so changes to the alias list in
  ``stackometer.skills`` apply to all postings without re-querying the model.

``ai_query`` only exists in Databricks; everything else also runs on a local Spark session.
"""

from __future__ import annotations

import re

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql import types as T

from . import skills as _skills
from .skills import MAX_DESCRIPTION_CHARS, PROMPT_TEMPLATE, RESPONSE_FORMAT, extract_skills

DEFAULT_ENDPOINT = "databricks-gpt-oss-120b"

# Bump when PROMPT_TEMPLATE or RESPONSE_FORMAT changes meaningfully. Stored with each
# extraction; postings made with an older version are re-sent only if you ask for it
# (``pending_postings(..., prompt_version=...)``).
PROMPT_VERSION = 2  # 2: category os -> systems_infrastructure

EXTRACTIONS_COLUMNS = """
    source         STRING    NOT NULL,
    id             STRING    NOT NULL,
    content_hash   STRING    NOT NULL COMMENT 'sha256 of title + description that was sent',
    model          STRING    COMMENT 'Serving endpoint used',
    prompt_version INT,
    response       STRING    COMMENT 'Raw JSON returned by the model',
    error          STRING    COMMENT 'ai_query error, NULL on success',
    extracted_at   TIMESTAMP
"""

SKILLS_COLUMNS = """
    source   STRING  NOT NULL,
    id       STRING  NOT NULL,
    skill    STRING  NOT NULL COMMENT 'Canonical skill name',
    category STRING  NOT NULL,
    required BOOLEAN COMMENT 'false if the posting marks it as nice to have',
    raw_name STRING  COMMENT 'Skill as the model wrote it'
"""

SKILL_ARRAY = T.ArrayType(T.StructType([
    T.StructField("skill", T.StringType()),
    T.StructField("category", T.StringType()),
    T.StructField("required", T.BooleanType()),
    T.StructField("raw_name", T.StringType()),
]))


def ensure_tables(spark: SparkSession, extractions: str, skills: str) -> None:
    spark.sql(f"CREATE TABLE IF NOT EXISTS {extractions} ({EXTRACTIONS_COLUMNS}) USING DELTA")
    spark.sql(f"CREATE TABLE IF NOT EXISTS {skills} ({SKILLS_COLUMNS}) USING DELTA")


def content_hash() -> Column:
    return F.sha2(F.concat_ws("\u0001", F.coalesce("title", F.lit("")),
                              F.coalesce("description", F.lit(""))), 256)


def prompt_column(max_chars: int = MAX_DESCRIPTION_CHARS) -> Column:
    """Same text as ``skills.build_prompt(title, description)``, built in Spark."""
    head, rest = PROMPT_TEMPLATE.split("{title}")
    middle, tail = rest.split("{description}")
    return F.concat(
        F.lit(head), F.coalesce(F.col("title"), F.lit("")),
        F.lit(middle), F.coalesce(F.substring("description", 1, max_chars), F.lit("")),
        F.lit(tail),
    )


def pending_postings(spark: SparkSession, bronze: str, extractions: str, limit: int | None = None,
                     prompt_version: int | None = None) -> DataFrame:
    """Bronze postings that need a model call, newest first.

    A posting is pending if it was never extracted, its text changed since, or the last
    call failed. With ``prompt_version``, postings extracted with an older version are
    pending too.
    """
    done = spark.table(extractions).select("source", "id", "content_hash", "error", "prompt_version")
    stale = (F.col("e.content_hash").isNull()
             | (F.col("e.content_hash") != F.col("b.content_hash"))
             | F.col("e.error").isNotNull())
    if prompt_version is not None:
        stale = stale | (F.coalesce(F.col("e.prompt_version"), F.lit(0)) < prompt_version)
    df = (
        spark.table(bronze)
        .where(F.col("title").isNotNull() | F.col("description").isNotNull())
        .withColumn("content_hash", content_hash())
        .alias("b")
        .join(done.alias("e"), ["source", "id"], "left")
        .where(stale)
        .select("source", "id", "b.title", "b.description", "b.content_hash", "b.posted_at")
        .orderBy(F.col("posted_at").desc_nulls_last(), "source", "id")
    )
    return df.limit(limit) if limit else df


def ai_query_column(endpoint: str, max_tokens: int = 4000) -> Column:
    """``ai_query`` on the prompt, returning struct<result: STRING, errorMessage: STRING>."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", endpoint):
        raise ValueError(f"Unexpected endpoint name: {endpoint!r}")
    if "'" in RESPONSE_FORMAT:
        raise ValueError("RESPONSE_FORMAT must not contain single quotes")
    return F.expr(f"""
        ai_query('{endpoint}', prompt,
                 responseFormat => '{RESPONSE_FORMAT}',
                 modelParameters => named_struct('temperature', 0.0, 'max_tokens', {int(max_tokens)}),
                 failOnError => false)
    """)


def run_extraction(pending: DataFrame, endpoint: str, query: Column | None = None) -> DataFrame:
    """Add the model call to ``pending``. Rows have the ``posting_extractions`` columns.

    ``query`` replaces the ai_query call (tests use a fake that returns the same struct).
    """
    query = query if query is not None else ai_query_column(endpoint)
    return (
        pending.withColumn("prompt", prompt_column())
        .withColumn("_r", query)
        .select(
            "source", "id", "content_hash",
            F.lit(endpoint).alias("model"),
            F.lit(PROMPT_VERSION).alias("prompt_version"),
            F.col("_r.result").alias("response"),
            F.col("_r.errorMessage").alias("error"),
            F.current_timestamp().alias("extracted_at"),
        )
    )


def save_extractions(spark: SparkSession, batch: DataFrame, staging: str, extractions: str) -> DataFrame:
    """Write ``batch`` to ``staging`` first, then MERGE it into ``extractions``.

    The staging write runs the model calls exactly once; the MERGE then reads the stored
    results, so a retried or re-planned MERGE never calls the model again.
    """
    batch.createOrReplaceTempView("extraction_batch")
    spark.sql(f"CREATE OR REPLACE TABLE {staging} USING DELTA AS SELECT * FROM extraction_batch")
    return spark.sql(f"""
        MERGE INTO {extractions} AS t
        USING {staging} AS s
          ON t.source = s.source AND t.id = s.id
        WHEN MATCHED THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *
    """)


def skills_frame(spark: SparkSession, extractions: str) -> DataFrame:
    """Parse and normalize every successful extraction into ``posting_skills`` rows."""
    # Ship stackometer.skills inside the UDF: executors (e.g. on serverless) don't have the
    # repo on their Python path.
    from pyspark import cloudpickle
    cloudpickle.register_pickle_by_value(_skills)
    parse = F.udf(extract_skills, SKILL_ARRAY)
    return (
        spark.table(extractions)
        .where(F.col("error").isNull() & F.col("response").isNotNull())
        .select("source", "id", F.explode(parse("response")).alias("s"))
        .select("source", "id", "s.skill", "s.category", "s.required", "s.raw_name")
    )


def rebuild_skills(spark: SparkSession, extractions: str, skills: str) -> None:
    skills_frame(spark, extractions).createOrReplaceTempView("rebuilt_skills")
    spark.sql(f"INSERT OVERWRITE {skills} SELECT * FROM rebuilt_skills")


def summary(spark: SparkSession, extractions: str, skills: str, top: int = 30) -> DataFrame:
    """Top skills by number of postings, with how often they are a hard requirement."""
    total = spark.table(extractions).where("error IS NULL").count()
    return spark.sql(f"""
        SELECT skill, category,
               count(*)                          AS postings,
               round(100 * count(*) / {max(total, 1)}, 1) AS pct_of_postings,
               count_if(required)                AS required_in
        FROM {skills}
        GROUP BY skill, category
        ORDER BY postings DESC, skill
        LIMIT {int(top)}
    """)
