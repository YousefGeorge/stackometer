# Databricks notebook source
# MAGIC %md
# MAGIC # Gold: which skills are in demand right now
# MAGIC
# MAGIC Rebuilds three small tables from `bronze.postings` and `silver.posting_skills`:
# MAGIC
# MAGIC | Table | One row per | Answers |
# MAGIC |---|---|---|
# MAGIC | `gold.skill_demand` | skill | Share of postings from the last `window_days` days that ask for it, vs. the window before (`trend`: new / rising / falling / stable) |
# MAGIC | `gold.category_demand` | category | Same per category, plus its top 5 skills |
# MAGIC | `gold.skill_weekly` | skill and week | Postings and share per calendar week, for trend charts |
# MAGIC
# MAGIC A posting counts on the day it was published (`posted_at`, else the day we first saw it), and only once
# MAGIC silver extracted it, so shares aren't skewed by postings still waiting for the model.
# MAGIC `trend` is NULL until there is data for the previous window. Logic: `stackometer/gold.py`, tested with pytest.

# COMMAND ----------

dbutils.widgets.text("catalog", "stackometer", "Catalog")
dbutils.widgets.text("window_days", "30", "Window in days")
dbutils.widgets.text("weeks", "12", "Weeks in skill_weekly")
dbutils.widgets.text("min_change_pp", "1.0", "Share change (pp) that counts as rising/falling")
dbutils.widgets.text("as_of", "", "Last day of the window, YYYY-MM-DD (empty = today)")

import datetime as dt

CATALOG = dbutils.widgets.get("catalog")
WINDOW_DAYS = int(dbutils.widgets.get("window_days"))
WEEKS = int(dbutils.widgets.get("weeks"))
MIN_CHANGE_PP = float(dbutils.widgets.get("min_change_pp"))
AS_OF = dt.date.fromisoformat(dbutils.widgets.get("as_of") or str(dt.datetime.now(dt.timezone.utc).date()))

BRONZE = f"{CATALOG}.bronze.postings"
EXTRACTIONS = f"{CATALOG}.silver.posting_extractions"
SKILLS = f"{CATALOG}.silver.posting_skills"
GOLD = f"{CATALOG}.gold"

# COMMAND ----------

# Make the repo root importable (this notebook sits in <repo>/notebooks/).
import os
import sys

repo_root = os.path.abspath("..")
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from stackometer import gold

# COMMAND ----------

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {GOLD}")

skill_df, category_df = gold.demand(spark, BRONZE, EXTRACTIONS, SKILLS, AS_OF,
                                    window_days=WINDOW_DAYS, min_change_pp=MIN_CHANGE_PP)
gold.save(spark, skill_df, f"{GOLD}.skill_demand")
gold.save(spark, category_df, f"{GOLD}.category_demand")
gold.save(spark, gold.skill_weekly(spark, BRONZE, EXTRACTIONS, SKILLS, AS_OF, weeks=WEEKS),
          f"{GOLD}.skill_weekly")
print(f"Window {gold.windows(AS_OF, WINDOW_DAYS)[0]}, weeks since {gold.first_week(AS_OF, WEEKS)}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Top skills right now

# COMMAND ----------

display(spark.sql(f"""
    SELECT rank, skill, category, postings, share_pct, required_pct, change_pp, trend, total_postings
    FROM {GOLD}.skill_demand ORDER BY rank, skill LIMIT 40
"""))

# COMMAND ----------

display(spark.sql(f"""
    SELECT rank, category, postings, share_pct, change_pp, trend, top_skills
    FROM {GOLD}.category_demand ORDER BY rank, category
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Biggest movers (skills in at least 1% of postings)

# COMMAND ----------

display(spark.sql(f"""
    SELECT skill, category, share_prev_pct, share_pct, change_pp, trend, postings
    FROM {GOLD}.skill_demand
    WHERE trend IS NOT NULL AND (share_pct >= 1 OR share_prev_pct >= 1)
    ORDER BY abs(change_pp) DESC, skill LIMIT 20
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Weekly share of the current top 10 (use the chart view)

# COMMAND ----------

display(spark.sql(f"""
    SELECT w.week_start, w.skill, w.share_pct, w.complete_week
    FROM {GOLD}.skill_weekly w
    JOIN (SELECT skill FROM {GOLD}.skill_demand ORDER BY rank LIMIT 10) t USING (skill)
    ORDER BY w.week_start, w.skill
"""))
