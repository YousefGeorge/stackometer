# Databricks notebook source
# MAGIC %md
# MAGIC # Silver: skills per posting → `silver.posting_skills`
# MAGIC
# MAGIC 1. Picks bronze postings that are new, changed (title/description hash) or failed last time.
# MAGIC 2. Sends at most `max_postings` of them (newest first) to a Foundation Model endpoint with `ai_query`
# MAGIC    and stores the raw JSON in `silver.posting_extractions`. Leftovers are picked up by the next run.
# MAGIC 3. Rebuilds `silver.posting_skills` (one row per posting + skill) from all stored responses, using the
# MAGIC    alias list in `stackometer/skills.py`. No model calls here, so alias changes apply to everything.
# MAGIC
# MAGIC Prompt, parsing and normalization live in `stackometer/skills.py` and are tested locally with pytest.

# COMMAND ----------

dbutils.widgets.text("catalog", "stackometer", "Catalog")
dbutils.widgets.text("endpoint", "databricks-gpt-oss-120b", "Model endpoint")
dbutils.widgets.text("max_postings", "2000", "Max postings sent to the model per run (0 = none)")
dbutils.widgets.dropdown("redo_older_prompts", "false", ["true", "false"],
                         "Re-extract postings made with an older prompt version")

CATALOG = dbutils.widgets.get("catalog")
ENDPOINT = dbutils.widgets.get("endpoint")
MAX_POSTINGS = int(dbutils.widgets.get("max_postings"))
REDO_OLDER_PROMPTS = dbutils.widgets.get("redo_older_prompts") == "true"

BRONZE = f"{CATALOG}.bronze.postings"
EXTRACTIONS = f"{CATALOG}.silver.posting_extractions"
SKILLS = f"{CATALOG}.silver.posting_skills"
STAGING = f"{CATALOG}.silver.extraction_batch"

# COMMAND ----------

# Make the repo root importable (this notebook sits in <repo>/notebooks/).
import os
import sys

repo_root = os.path.abspath("..")
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from stackometer import silver

# COMMAND ----------

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.silver")
silver.ensure_tables(spark, EXTRACTIONS, SKILLS)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Extract skills from new or changed postings

# COMMAND ----------

pending_all = silver.pending_postings(
    spark, BRONZE, EXTRACTIONS,
    prompt_version=silver.PROMPT_VERSION if REDO_OLDER_PROMPTS else None,
)
n_pending = pending_all.count()
batch_size = min(n_pending, MAX_POSTINGS)
print(f"{n_pending} posting(s) pending, sending {batch_size} to {ENDPOINT}")

if batch_size:
    pending = silver.pending_postings(
        spark, BRONZE, EXTRACTIONS, limit=batch_size,
        prompt_version=silver.PROMPT_VERSION if REDO_OLDER_PROMPTS else None,
    )
    batch = silver.run_extraction(pending, ENDPOINT)
    display(silver.save_extractions(spark, batch, STAGING, EXTRACTIONS))

    errors = spark.table(STAGING).where("error IS NOT NULL")
    n_errors = errors.count()
    print(f"{batch_size - n_errors} ok, {n_errors} failed (failed ones are retried next run)")
    if n_errors:
        display(errors.groupBy("error").count().orderBy("count", ascending=False).limit(10))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Rebuild `posting_skills`

# COMMAND ----------

silver.rebuild_skills(spark, EXTRACTIONS, SKILLS)
print(f"{spark.table(SKILLS).count()} skill rows")

# COMMAND ----------

display(silver.summary(spark, EXTRACTIONS, SKILLS, top=40))
