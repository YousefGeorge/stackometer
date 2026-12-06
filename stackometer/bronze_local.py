"""Run the bronze ingest on your own machine with pyspark + delta-spark (needs Java 17 or 21).

Examples:
    python -m stackometer.bronze_local                         # landing/ -> ./warehouse/bronze_postings
    python -m stackometer.bronze_local --delete-after-load     # same, and delete loaded files like Databricks does
    python -m stackometer.bronze_local --show 10               # print 10 rows after the merge
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def build_spark():
    from delta import configure_spark_with_delta_pip
    from pyspark.sql import SparkSession

    # Python workers must use this interpreter, not whatever python3 is first on PATH.
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)

    builder = (
        SparkSession.builder.appName("stackometer-bronze-local")
        .master("local[*]")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.showConsoleProgress", "false")
    )
    return configure_spark_with_delta_pip(builder).getOrCreate()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--input", type=Path, default=Path("landing"), help="folder with <board>/<day>.jsonl files")
    p.add_argument("--table-path", type=Path, default=Path("warehouse/bronze_postings"),
                   help="folder of the local Delta table")
    p.add_argument("--delete-after-load", action="store_true")
    p.add_argument("--show", type=int, default=0, help="print N rows after the merge")
    args = p.parse_args(argv)

    files = sorted(str(f.resolve()) for f in args.input.rglob("*.jsonl"))
    if not files:
        print(f"No .jsonl files under {args.input}")
        return 0
    print(f"{len(files)} file(s) to load:", *files, sep="\n  ")

    from . import bronze

    spark = build_spark()
    spark.sparkContext.setLogLevel("WARN")
    table = f"delta.`{args.table_path.resolve()}`"

    bronze.ingest(spark, files, table).show(truncate=False)
    bronze.summary(spark, table).show(truncate=False)
    if args.show:
        spark.table(table).orderBy("last_seen", ascending=False).show(args.show, truncate=60)

    if args.delete_after_load:
        for f in files:
            Path(f).unlink()
        print(f"Deleted {len(files)} file(s)")
    spark.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
