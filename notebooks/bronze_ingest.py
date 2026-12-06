# Databricks notebook source
# MAGIC %md
# MAGIC # Bronze ingest: landing files → `bronze.postings`
# MAGIC
# MAGIC Reads every `*.jsonl` file the daily GitHub job uploaded to `/Volumes/<catalog>/landing/raw/<board>/`,
# MAGIC upserts them into `<catalog>.bronze.postings` on `(source, id)`, then deletes the loaded files.
# MAGIC
# MAGIC The merge logic lives in `stackometer/bronze.py`, so the same code runs locally
# MAGIC (`python -m stackometer.bronze_local`). Safe to re-run: a file is only deleted after its MERGE succeeded.

# COMMAND ----------

dbutils.widgets.text("catalog", "stackometer", "Catalog")
dbutils.widgets.dropdown("delete_after_load", "true", ["true", "false"], "Delete files after load")

CATALOG = dbutils.widgets.get("catalog")
DELETE_AFTER_LOAD = dbutils.widgets.get("delete_after_load") == "true"
LANDING = f"/Volumes/{CATALOG}/landing/raw"
TABLE = f"{CATALOG}.bronze.postings"

# COMMAND ----------

# Make the repo root importable (this notebook sits in <repo>/notebooks/).
import os
import sys

repo_root = os.path.abspath("..")
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from stackometer import bronze

# COMMAND ----------

# MAGIC %md
# MAGIC ## Setup (only does something the first time)

# COMMAND ----------

try:
    spark.sql(f"CREATE CATALOG IF NOT EXISTS {CATALOG}")
except Exception as e:  # noqa: BLE001
    print(f"Could not create catalog {CATALOG!r} ({e}).\n"
          "If your workspace doesn't allow new catalogs, set the 'catalog' widget to 'workspace' "
          "and the GitHub variable STACKOMETER_VOLUME to /Volumes/workspace/landing/raw.")
    raise

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.landing")
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.bronze")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.landing.raw")
bronze.ensure_table(spark, TABLE)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Find new landing files

# COMMAND ----------

def list_jsonl(path):
    try:
        entries = dbutils.fs.ls(path)
    except Exception:  # folder doesn't exist yet
        return []
    files = []
    for e in entries:
        if e.isDir():
            files += list_jsonl(e.path)
        elif e.name.endswith(".jsonl"):
            files.append(e.path)
    return files

files = sorted(list_jsonl(LANDING))
print(f"{len(files)} file(s) to load:", *files, sep="\n  ")
if not files:
    dbutils.notebook.exit("No new files")

# COMMAND ----------

# MAGIC %md
# MAGIC ## MERGE into bronze

# COMMAND ----------

display(bronze.ingest(spark, files, TABLE))

# COMMAND ----------

if DELETE_AFTER_LOAD:
    for f in files:
        dbutils.fs.rm(f)
    print(f"Deleted {len(files)} file(s)")
else:
    print("Kept the files (delete_after_load = false)")

# COMMAND ----------

display(bronze.summary(spark, TABLE))
