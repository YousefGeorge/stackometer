# Stackometer

Which IT skills do German job postings ask for right now? Stackometer fetches IT job
postings from the [Bundesagentur für Arbeit job search](https://www.arbeitsagentur.de/jobsuche/)
every day, extracts the skills with an LLM, counts them, and publishes the result as a
one-page website with the top skills, categories, weekly trends and a map by region.

**Live [site](https://yousefgeorge.github.io/stackometer/):**

[![Stackometer website](docs/screenshot.png)](https://yousefgeorge.github.io/stackometer/)

**Findings as of 8 Dec 2026** (16,722 postings from the previous 30 days; see the live site for current numbers): over half of the postings
with a known location (54%) are in Baden-Württemberg, Nordrhein-Westfalen and Bayern. The most
requested skills are for IT operations and administration: Windows (14.5% of postings), Linux
(11.4%), Microsoft 365, Windows Server and Active Directory.

## How it works

```
GitHub Actions (daily, 04:52 UTC)
  fetch ──► landing/*.jsonl ──► Databricks Volume
                                     │ file arrival triggers the job
                                     ▼
          Databricks job: bronze_ingest ─► silver_skills ─► gold_demand
                                     │
  wait for the job ◄─────────────────┘
  export_site (SQL warehouse) ──► site/data/*.json ──► GitHub Pages
```

| Layer   | Where                                                                 | What it holds                                                         |
| ------- | --------------------------------------------------------------------- | --------------------------------------------------------------------- |
| Landing | `/Volumes/stackometer/landing/raw/<board>/<date>.jsonl`               | One file per board and day, as fetched                                |
| Bronze  | `stackometer.bronze.postings`                                         | One row per posting (merged from all landing files), incl. region     |
| Silver  | `stackometer.silver.posting_extractions`, `posting_skills`            | Model output per posting, and one row per posting and canonical skill |
| Gold    | `stackometer.gold.skill_demand`, `category_demand`, `skill_weekly`, … | Shares and trends over the last 30 days                               |

- **Fetch** (`stackometer/fetch.py`, `stackometer/boards/`): pages through the job search per
  Berufsfeld and loads each posting's description. Boards share one `Posting` schema, so more
  boards can be added in `stackometer/boards/`.
- **Silver** (`notebooks/silver_skills.py`): sends pending postings to a Foundation Model endpoint
  with `ai_query` (at most `max_postings` per run, default 2000). Skill names are cleaned up and
  merged with the alias list in `stackometer/skills.py`.
- **Gold** (`notebooks/gold_demand.py`): rebuilt on every run.
- **Website** (`site/`): static Preact + htm and Chart.js from a CDN, no build step.
  Without exported data it falls back to `site/data/sample/`.

## Setup

Requires Python 3.11 or newer.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt     # requirements.txt alone is enough for fetch/export
```

Create a `.env` (it is git-ignored) for the commands that talk to Databricks:

```bash
DATABRICKS_HOST=https://<workspace>.cloud.databricks.com
DATABRICKS_CLIENT_ID=<service principal application id>
DATABRICKS_CLIENT_SECRET=<service principal OAuth secret>
DATABRICKS_JOB_ID=<job id>              # optional, for wait_job
DATABRICKS_WAREHOUSE_ID=<warehouse id>  # optional, export_site picks the first visible one
```

Load it with `set -a; . ./.env; set +a`.

### Databricks

1. Create the catalog `stackometer` with a Volume `landing.raw`.
2. Add this repository as a Git folder and create a job with three notebook tasks
   (`bronze_ingest` → `silver_skills` → `gold_demand`) and a file-arrival trigger on the Volume.
   Turn on queueing. After pushing changes, pull the Git folder in Databricks.
3. Give the service principal write access to the Volume, **Can Manage Run** on the job and
   **Can Use** on the SQL warehouse.

### GitHub

| Name                       | Kind               | Needed for                                               |
| -------------------------- | ------------------ | -------------------------------------------------------- |
| `DATABRICKS_HOST`          | secret             | upload, wait, export                                     |
| `DATABRICKS_CLIENT_ID`     | secret             | upload, wait, export                                     |
| `DATABRICKS_CLIENT_SECRET` | secret             | upload, wait, export (not with `github-oidc`)            |
| `DATABRICKS_JOB_ID`        | secret or variable | waiting for the job before the export                    |
| `DATABRICKS_WAREHOUSE_ID`  | variable           | optional, export                                         |
| `DATABRICKS_AUTH_TYPE`     | variable           | optional, `github-oidc` for federation                   |
| `STACKOMETER_VOLUME`       | variable           | optional, defaults to `/Volumes/stackometer/landing/raw` |

Set **Settings → Pages → Source** to **GitHub Actions**.

## Running locally

```bash
python -m stackometer.fetch --limit 20                  # quick test, writes landing/
python -m stackometer.fetch --days 30 --upload          # backfill and upload
python -m stackometer.fetch --days 30 --resume --upload # continue a stopped fetch from today
python -m stackometer.wait_job --since <epoch ms>       # wait for the Databricks job

python -m stackometer.export_site                       # gold tables -> site/data/*.json
python -m stackometer.export_site --sample              # regenerate site/data/sample/
python -m http.server -d site                           # open http://localhost:8000

pytest
```

A file-arrival trigger only fires for a new file name. A second upload on the same day
overwrites that day's file, so start the job with **Run now**.

## License

GPL-3.0, see [LICENSE](LICENSE).
