"""Bronze layer: upsert landing JSON Lines files into the postings Delta table.

The same functions run in Databricks (table = "stackometer.bronze.postings") and on a
laptop with pyspark + delta-spark (table = "delta.`/path/to/folder`"). See
``stackometer.bronze_local`` for the local runner.
"""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

LANDING_SCHEMA = """
    source STRING, id STRING, url STRING, title STRING, description STRING,
    city STRING, region STRING, posted_at STRING, fetched_at STRING
"""

TABLE_COLUMNS = """
    source      STRING    NOT NULL COMMENT 'Job board name, e.g. arbeitsagentur',
    id          STRING    NOT NULL COMMENT 'Posting id on that board',
    url         STRING,
    title       STRING,
    description STRING,
    city        STRING,
    region      STRING    COMMENT 'Region (German state) of the work location',
    posted_at   DATE      COMMENT 'Publication date reported by the board',
    fetched_at  TIMESTAMP COMMENT 'When the latest version was fetched',
    first_seen  TIMESTAMP COMMENT 'First time we fetched this posting',
    last_seen   TIMESTAMP COMMENT 'Last time we fetched this posting'
"""


def ensure_table(spark: SparkSession, table: str) -> None:
    """Create the bronze table if it doesn't exist. ``table`` is a name or delta.`path`."""
    spark.sql(f"CREATE TABLE IF NOT EXISTS {table} ({TABLE_COLUMNS}) USING DELTA")
    # Columns added after the table was first created.
    if "region" not in spark.table(table).columns:
        spark.sql(f"ALTER TABLE {table} ADD COLUMNS (region STRING COMMENT "
                  "'Region (German state) of the work location' AFTER city)")


def read_landing(spark: SparkSession, files: list[str]) -> DataFrame:
    """Read landing files and keep only the latest version of each (source, id)."""
    raw = spark.read.schema(LANDING_SCHEMA).json(files)
    newest_first = Window.partitionBy("source", "id").orderBy(F.col("fetched_at").desc())
    return (
        raw.where(F.col("source").isNotNull() & F.col("id").isNotNull())
        .withColumn("posted_at", F.to_date("posted_at"))
        .withColumn("fetched_at", F.to_timestamp("fetched_at"))
        .withColumn("_rn", F.row_number().over(newest_first))
        .where("_rn = 1")
        .drop("_rn")
    )


def merge_into(spark: SparkSession, incoming: DataFrame, table: str) -> DataFrame:
    """MERGE ``incoming`` into ``table`` on (source, id). Returns Delta's metrics row."""
    incoming.createOrReplaceTempView("incoming_postings")
    return spark.sql(f"""
        MERGE INTO {table} AS t
        USING incoming_postings AS s
          ON t.source = s.source AND t.id = s.id
        WHEN MATCHED THEN UPDATE SET
            url         = s.url,
            title       = s.title,
            description = coalesce(s.description, t.description),
            city        = s.city,
            region      = coalesce(s.region, t.region),
            posted_at   = s.posted_at,
            fetched_at  = greatest(t.fetched_at, s.fetched_at),
            first_seen  = least(t.first_seen, s.fetched_at),
            last_seen   = greatest(t.last_seen, s.fetched_at)
        WHEN NOT MATCHED THEN INSERT
            (source, id, url, title, description, city, region, posted_at, fetched_at, first_seen, last_seen)
            VALUES (s.source, s.id, s.url, s.title, s.description, s.city, s.region, s.posted_at,
                    s.fetched_at, s.fetched_at, s.fetched_at)
    """)


def ingest(spark: SparkSession, files: list[str], table: str) -> DataFrame:
    """Create the table if needed, then upsert ``files`` into it."""
    ensure_table(spark, table)
    return merge_into(spark, read_landing(spark, files), table)


def summary(spark: SparkSession, table: str) -> DataFrame:
    return spark.sql(f"""
        SELECT source,
               count(*)                          AS postings,
               count_if(description IS NOT NULL) AS with_description,
               min(first_seen)                   AS first_seen,
               max(last_seen)                    AS last_seen
        FROM {table}
        GROUP BY source
    """)
