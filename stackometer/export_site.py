"""Export the gold tables (plus a few extras) to small JSON files for the website.

The page in ``site/`` reads these files, so visitors never touch Databricks.

Examples:
    python -m stackometer.export_site               # real data -> site/data/*.json
    python -m stackometer.export_site --sample      # made-up data -> site/data/sample/*.json
    python -m http.server -d site                   # then open http://localhost:8000

Real data needs the same credentials as the upload (DATABRICKS_HOST, DATABRICKS_CLIENT_ID,
DATABRICKS_CLIENT_SECRET, e.g. ``source .env``) and a SQL warehouse: set
DATABRICKS_WAREHOUSE_ID, or the first warehouse the service principal can see is used.
The service principal needs SELECT on the gold tables, and on ``bronze.postings``,
``silver.posting_extractions`` and ``silver.posting_skills`` for co-occurring skills and
example postings.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import os
import random
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("stackometer.export_site")

DEFAULT_OUT = Path("site/data")
STATIC_TOP = 10         # skills written into index.html for visitors and bots without JavaScript
MAX_SKILLS = 500        # skills in skills.json / weekly.json (long tail is noise)
DETAIL_SKILLS = 200     # skills that get co-occurrence and example postings
TOP_PAIRS = 8
EXAMPLES = 5


def queries(catalog: str, max_skills: int = MAX_SKILLS,
            detail_skills: int = DETAIL_SKILLS) -> dict[str, str]:
    """SQL for every exported dataset. Column names follow ``stackometer.gold``."""
    if not re.fullmatch(r"[A-Za-z0-9_]+", catalog):
        raise ValueError(f"Unexpected catalog name: {catalog!r}")
    g, s, b = f"{catalog}.gold", f"{catalog}.silver", f"{catalog}.bronze"
    top = f"SELECT skill FROM {g}.skill_demand ORDER BY postings DESC, skill LIMIT {int(detail_skills)}"
    # Same postings as gold: extracted successfully, dated by posted_at else first_seen,
    # inside the current window of skill_demand.
    posts = f"""
        SELECT p.source, p.id, p.title, p.city, p.url, {{extra}}
               coalesce(p.posted_at, to_date(p.first_seen)) AS day
        FROM {b}.postings p
        JOIN {s}.posting_extractions e USING (source, id)
        CROSS JOIN (SELECT max(as_of) AS as_of, max(window_days) AS window_days
                    FROM {g}.skill_demand) w
        WHERE e.error IS NULL AND e.response IS NOT NULL
          AND coalesce(p.posted_at, to_date(p.first_seen))
              BETWEEN date_sub(w.as_of, w.window_days - 1) AND w.as_of"""
    ps = f"SELECT DISTINCT source, id, skill FROM {s}.posting_skills"
    plain = posts.replace("{extra}", "")
    with_region = posts.replace("{extra}", "p.region,")
    return {
        "skills": f"""
            SELECT rank, skill, category, postings, share_pct, required_pct, postings_prev,
                   share_prev_pct, change_pp, trend, total_postings, as_of, window_days
            FROM {g}.skill_demand ORDER BY rank, skill LIMIT {int(max_skills)}""",
        "categories": f"""
            SELECT rank, category, postings, share_pct, required_pct, postings_prev,
                   share_prev_pct, change_pp, trend, top_skills
            FROM {g}.category_demand ORDER BY rank, category""",
        "weekly": f"""
            SELECT week_start, skill, category, postings, total_postings, share_pct, complete_week
            FROM {g}.skill_weekly
            WHERE skill IN (SELECT skill FROM {g}.skill_demand ORDER BY postings DESC, skill
                            LIMIT {int(max_skills)})
            ORDER BY week_start, skill""",
        "pairs": f"""
            WITH posts AS ({plain}),
                 ps AS (SELECT x.* FROM ({ps}) x JOIN posts USING (source, id)),
                 pairs AS (
                   SELECT a.skill, c.skill AS other, count(*) AS together
                   FROM ps a JOIN ({top}) t USING (skill)
                   JOIN ps c ON a.source = c.source AND a.id = c.id AND a.skill <> c.skill
                   GROUP BY a.skill, c.skill),
                 ranked AS (
                   SELECT *, row_number() OVER (PARTITION BY skill ORDER BY together DESC, other) AS rn
                   FROM pairs)
            SELECT skill, other, together FROM ranked WHERE rn <= {TOP_PAIRS}
            ORDER BY skill, rn""",
        "examples": f"""
            WITH posts AS ({plain}),
                 ranked AS (
                   SELECT x.skill, p.title, p.city, p.url, p.day,
                          row_number() OVER (PARTITION BY x.skill ORDER BY p.day DESC, p.id) AS rn
                   FROM ({ps}) x JOIN posts p USING (source, id) JOIN ({top}) t USING (skill))
            SELECT skill, title, city, url, day FROM ranked WHERE rn <= {EXAMPLES}
            ORDER BY skill, rn""",
        # Needs bronze.postings.region (added after the first bronze runs, NULL for older rows).
        "regions": f"""
            WITH posts AS ({with_region}),
                 ps AS (SELECT source, id, skill, max(coalesce(required, true)) AS required
                        FROM {s}.posting_skills GROUP BY source, id, skill),
                 top AS (SELECT skill FROM {g}.skill_demand ORDER BY postings DESC, skill
                         LIMIT {int(max_skills)})
            SELECT coalesce(p.region, '') AS region, NULL AS skill, count(*) AS postings,
                   NULL AS required_in
            FROM posts p GROUP BY 1
            UNION ALL
            SELECT p.region, x.skill, count(*), count_if(x.required)
            FROM posts p JOIN ps x USING (source, id) JOIN top USING (skill)
            WHERE p.region IS NOT NULL
            GROUP BY 1, 2""",
    }


# ---------------------------------------------------------------- shaping (pure, tested)

def shape(rows: dict[str, list[dict]], generated_at: datetime) -> dict[str, object]:
    """Turn query rows into the JSON files the page loads."""
    skills = rows["skills"]
    first = skills[0] if skills else {}
    weekly = rows["weekly"]
    weeks = sorted({str(r["week_start"]) for r in weekly})
    idx = {w: i for i, w in enumerate(weeks)}
    totals, complete = [0] * len(weeks), [False] * len(weeks)
    series: dict[str, list[int]] = {}
    for r in weekly:
        i = idx[str(r["week_start"])]
        totals[i] = r["total_postings"]
        complete[i] = bool(r["complete_week"])
        series.setdefault(r["skill"], [0] * len(weeks))[i] = r["postings"]

    details: dict[str, dict] = {}
    for r in rows["pairs"]:
        details.setdefault(r["skill"], {"pairs": [], "examples": []})["pairs"].append(
            [r["other"], r["together"]])
    for r in rows["examples"]:
        details.setdefault(r["skill"], {"pairs": [], "examples": []})["examples"].append(
            {"title": r["title"], "city": r["city"], "url": r["url"], "day": str(r["day"])})

    regions = {"totals": {}, "unknown": 0, "skills": {}}
    for r in rows.get("regions", []):
        if r["skill"] is None:
            if r["region"]:
                regions["totals"][r["region"]] = r["postings"]
            else:
                regions["unknown"] += r["postings"]
        else:
            regions["skills"].setdefault(r["skill"], {})[r["region"]] = [r["postings"], r["required_in"]]

    keep = ("rank", "skill", "category", "postings", "share_pct", "required_pct",
            "postings_prev", "share_prev_pct", "change_pp", "trend")
    meta = {
        "generated_at": generated_at.isoformat(timespec="seconds"),
        "as_of": str(first.get("as_of", "")) or None,
        "window_days": first.get("window_days"),
        "total_postings": first.get("total_postings", 0),
        "skills_count": len(skills),
        "categories_count": len(rows["categories"]),
        "source": "Bundesagentur für Arbeit (Jobsuche)",
    }
    return {
        "meta.json": meta,
        "skills.json": [{k: r.get(k) for k in keep} for r in skills],
        "categories.json": rows["categories"],
        "weekly.json": {"weeks": weeks, "totals": totals, "complete": complete, "skills": series},
        "details.json": details,
        "regions.json": regions,
    }


def write(files: dict[str, object], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (out / name).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")),
                                encoding="utf-8")
        log.info("Wrote %s", out / name)


# ---------------------------------------------------------------- static index.html

def _day(iso: str | None) -> str:
    """'2026-12-07' or an ISO timestamp -> '7 December 2026'."""
    if not iso:
        return ""
    d = date.fromisoformat(iso[:10])
    return f"{d.day} {d:%B %Y}"


def static_parts(meta: dict, skills: list[dict], top: int = STATIC_TOP) -> dict[str, str]:
    """HTML for the marked blocks in index.html: meta tags for previews and the no-JS content."""
    e = html.escape
    best = skills[:top]
    total = meta.get("total_postings") or 0
    window = meta.get("window_days") or 30
    as_of, updated = _day(meta.get("as_of")), _day(meta.get("generated_at"))
    leaders = ", ".join(f"{r['skill']} {r['share_pct']}%" for r in best[:3])
    desc = (f"Top IT skills in {total:,} German job postings from the last {window} days"
            f"{f' (to {as_of})' if as_of else ''}: {leaders}. "
            f"Updated daily from the Bundesagentur für Arbeit job search.")
    title = "Stackometer: IT skills in demand in Germany"
    head = "\n".join([
        f'<meta name="description" content="{e(desc)}">',
        '  <meta property="og:type" content="website">',
        '  <meta property="og:site_name" content="Stackometer">',
        f'  <meta property="og:title" content="{e(title)}">',
        f'  <meta property="og:description" content="{e(desc)}">',
        '  <meta name="twitter:card" content="summary">',
    ])
    items = "\n".join(
        f'      <li><b>{e(r["skill"])}</b>: {r["share_pct"]}% of postings ({r["postings"]:,})</li>'
        for r in best)
    body = f"""<main class="wrap static">
    <h1>IT skills in demand in Germany</h1>
    <p>The {len(best)} skills most often asked for in {total:,} IT job postings from the last
      {window} days{f', as of {e(as_of)}' if as_of else ''}.</p>
    <ol>
{items}
    </ol>
    <p class="muted">Last updated: <time datetime="{e(meta.get('generated_at') or '')}">{e(updated)}</time>.
      Source: {e(meta.get('source') or '')}. Turn on JavaScript for charts, trends, the map and all
      {meta.get('skills_count') or len(skills)} skills.</p>
  </main>"""
    return {"meta": head, "static": body}


def fill_index(page: str, parts: dict[str, str]) -> str:
    """Replace the content between ``<!-- name ... -->`` and ``<!-- /name -->`` for each part."""
    for name, content in parts.items():
        pattern = re.compile(rf"(<!-- {name}\b[^>]*-->).*?(<!-- /{name} -->)", re.S)
        if not pattern.search(page):
            raise ValueError(f"index.html has no <!-- {name} --> block")
        page = pattern.sub(lambda m: f"{m.group(1)}\n  {content}\n  {m.group(2)}", page, count=1)
    return page


def write_index(files: dict[str, object], index: Path) -> None:
    page = fill_index(index.read_text(encoding="utf-8"),
                      static_parts(files["meta.json"], files["skills.json"]))
    index.write_text(page, encoding="utf-8")
    log.info("Wrote the top %d skills into %s", STATIC_TOP, index)


# ---------------------------------------------------------------- Databricks

_INT = {"BYTE", "SHORT", "INT", "LONG"}
_FLOAT = {"FLOAT", "DOUBLE", "DECIMAL"}


def _convert(value: str | None, type_name: str):
    if value is None:
        return None
    if type_name in _INT:
        return int(value)
    if type_name in _FLOAT:
        return float(value)
    if type_name == "BOOLEAN":
        return value.lower() == "true"
    if type_name in {"ARRAY", "STRUCT", "MAP"}:
        return json.loads(value)
    return value


def run_query(w, warehouse_id: str, sql: str, timeout_s: int = 600) -> list[dict]:
    """Run ``sql`` with the SQL statement API and return rows as dicts with Python types."""
    from databricks.sdk.service.sql import Disposition, Format, StatementState

    resp = w.statement_execution.execute_statement(
        statement=sql, warehouse_id=warehouse_id, wait_timeout="50s",
        disposition=Disposition.INLINE, format=Format.JSON_ARRAY)
    deadline = time.monotonic() + timeout_s
    while resp.status.state in (StatementState.PENDING, StatementState.RUNNING):
        if time.monotonic() > deadline:
            w.statement_execution.cancel_execution(resp.statement_id)
            raise TimeoutError(f"Query did not finish in {timeout_s}s")
        time.sleep(3)
        resp = w.statement_execution.get_statement(resp.statement_id)
    if resp.status.state != StatementState.SUCCEEDED:
        err = resp.status.error
        raise RuntimeError(f"Query {resp.status.state.value}: {err.message if err else ''}")

    cols = [(c.name, c.type_name.value if c.type_name else "STRING")
            for c in resp.manifest.schema.columns]
    out: list[dict] = []
    result = resp.result
    while result is not None:
        for row in result.data_array or []:
            out.append({n: _convert(v, t) for (n, t), v in zip(cols, row)})
        if result.next_chunk_index is None:
            break
        result = w.statement_execution.get_statement_result_chunk_n(
            resp.statement_id, result.next_chunk_index)
    return out


def pick_warehouse(w) -> str:
    wid = os.environ.get("DATABRICKS_WAREHOUSE_ID")
    if wid:
        return wid
    for wh in w.warehouses.list():
        log.info("Using SQL warehouse %s (%s)", wh.name, wh.id)
        return wh.id
    raise SystemExit("No SQL warehouse visible: set DATABRICKS_WAREHOUSE_ID or grant CAN USE on one")


def export(catalog: str, out: Path, index: Path | None = None) -> None:
    from databricks.sdk import WorkspaceClient

    w = WorkspaceClient()
    wid = pick_warehouse(w)
    rows = {}
    for name, sql in queries(catalog).items():
        t = time.monotonic()
        try:
            rows[name] = run_query(w, wid, sql)
        except RuntimeError as e:
            if name != "regions":
                raise
            # bronze.postings has no region column until the next bronze run.
            log.warning("No state data yet, the map stays empty: %s", str(e)[:200])
            rows[name] = []
            continue
        log.info("%s: %d rows in %.1fs", name, len(rows[name]), time.monotonic() - t)
    files = shape(rows, datetime.now(timezone.utc))
    write(files, out)
    if index:
        write_index(files, index)


# ---------------------------------------------------------------- sample data

_SAMPLE = {
    "programming_language": ["Python", "Java", "SQL", "JavaScript", "TypeScript", "C#", "C++", "Go",
                             "Kotlin", "PHP", "ABAP", "Rust"],
    "framework": [".NET", "Spring Boot", "React", "Angular", "Vue.js", "Node.js", "Django"],
    "database": ["PostgreSQL", "Microsoft SQL Server", "Oracle Database", "MySQL", "MongoDB"],
    "cloud": ["Microsoft Azure", "AWS", "Google Cloud"],
    "devops": ["Docker", "Kubernetes", "Git", "Jenkins", "Terraform", "Azure DevOps", "Ansible"],
    "data_ai": ["Power BI", "Databricks", "Apache Spark", "Tableau", "PyTorch"],
    "os": ["Linux", "Windows", "Windows Server", "macOS"],
    "networking": ["TCP/IP", "Cisco", "VPN", "Active Directory"],
    "security": ["ISO 27001", "Firewall", "SIEM"],
    "enterprise_software": ["SAP S/4HANA", "SAP ERP", "Salesforce", "Jira", "ServiceNow"],
    "embedded_automation": ["Siemens TIA Portal", "Siemens STEP 7", "PLC programming"],
    "tool": ["Microsoft Office", "Microsoft 365", "Confluence", "VMware"],
    "methodology": ["Scrum", "Agile methods", "ITIL", "Kanban"],
}
_TITLES = ["Softwareentwickler (m/w/d)", "IT-Systemadministrator (m/w/d)", "Data Engineer (m/w/d)",
           "Fachinformatiker Anwendungsentwicklung (m/w/d)", "Cloud Engineer (m/w/d)",
           "SAP Berater (m/w/d)", "DevOps Engineer (m/w/d)", "IT-Support Mitarbeiter (m/w/d)"]
_CITIES = ["Berlin", "München", "Hamburg", "Köln", "Frankfurt am Main", "Stuttgart", "Leipzig"]


def sample_rows(as_of: date, seed: int = 7, window_days: int = 30, weeks: int = 12) -> dict[str, list[dict]]:
    """Made-up rows in the shape of the real queries, for trying the page without Databricks."""
    rnd = random.Random(seed)
    total, total_prev = 4200, 3900
    pool = [(sk, cat) for cat, names in _SAMPLE.items() for sk in names]
    rnd.shuffle(pool)
    skills = []
    for i, (sk, cat) in enumerate(pool):
        share = round(max(0.3, 38 * 0.9 ** i * rnd.uniform(0.7, 1.3)), 1)
        prev = round(max(0.0, share + rnd.uniform(-3, 3) * share / 15), 1)
        if rnd.random() < 0.05:
            prev = 0.0
        postings = int(total * share / 100)
        postings_prev = int(total_prev * prev / 100)
        change = round(share - prev, 1)
        trend = ("new" if postings_prev == 0 else "rising" if change >= 1
                 else "falling" if change <= -1 else "stable")
        skills.append(dict(skill=sk, category=cat, postings=postings, share_pct=share,
                           required_pct=round(rnd.uniform(55, 95), 1), postings_prev=postings_prev,
                           share_prev_pct=prev, change_pp=change, trend=trend,
                           total_postings=total, as_of=as_of.isoformat(), window_days=window_days))
    skills.sort(key=lambda r: -r["postings"])
    for i, r in enumerate(skills):
        r["rank"] = i + 1

    categories = []
    for cat in _SAMPLE:
        mine = [r for r in skills if r["category"] == cat]
        postings = min(total, int(sum(r["postings"] for r in mine) * 0.7))
        prev = min(total_prev, int(sum(r["postings_prev"] for r in mine) * 0.7))
        share, share_prev = round(100 * postings / total, 1), round(100 * prev / total_prev, 1)
        change = round(share - share_prev, 1)
        categories.append(dict(category=cat, postings=postings, share_pct=share,
                               required_pct=round(rnd.uniform(60, 90), 1), postings_prev=prev,
                               share_prev_pct=share_prev, change_pp=change,
                               trend="rising" if change >= 1 else "falling" if change <= -1 else "stable",
                               top_skills=[r["skill"] for r in mine[:5]]))
    categories.sort(key=lambda r: -r["postings"])
    for i, r in enumerate(categories):
        r["rank"] = i + 1

    monday = as_of - timedelta(days=as_of.weekday())
    weekly = []
    for k in range(weeks):
        start = monday - timedelta(weeks=weeks - 1 - k)
        complete = start + timedelta(days=6) <= as_of
        wtotal = int(rnd.uniform(850, 1100) * (1 if complete else (as_of - start).days / 7 + 0.15))
        for r in skills:
            drift = 1 + r["change_pp"] / max(r["share_pct"], 1) * (k - weeks / 2) / weeks
            share = max(0.0, r["share_pct"] * drift * rnd.uniform(0.85, 1.15))
            weekly.append(dict(week_start=start.isoformat(), skill=r["skill"], category=r["category"],
                               postings=int(wtotal * share / 100), total_postings=wtotal,
                               share_pct=round(share, 1), complete_week=complete))

    pairs, examples = [], []
    for r in skills[:DETAIL_SKILLS]:
        others = rnd.sample([o for o in skills if o["skill"] != r["skill"]][:30], TOP_PAIRS)
        for o in sorted(others, key=lambda o: -o["postings"]):
            pairs.append(dict(skill=r["skill"], other=o["skill"],
                              together=int(r["postings"] * o["share_pct"] / 100 * rnd.uniform(1, 2.5))))
        for j in range(EXAMPLES):
            examples.append(dict(skill=r["skill"], title=rnd.choice(_TITLES), city=rnd.choice(_CITIES),
                                 url="https://www.arbeitsagentur.de/jobsuche/",
                                 day=(as_of - timedelta(days=j * 2)).isoformat()))
    # Rough population-like weights so the sample map looks plausible.
    weights = {"Nordrhein-Westfalen": 18, "Bayern": 16, "Baden-Württemberg": 14, "Niedersachsen": 8,
               "Hessen": 9, "Berlin": 8, "Sachsen": 4, "Hamburg": 5, "Rheinland-Pfalz": 3,
               "Schleswig-Holstein": 2.5, "Brandenburg": 1.5, "Thüringen": 1.5, "Sachsen-Anhalt": 1.2,
               "Mecklenburg-Vorpommern": 1, "Bremen": 1.2, "Saarland": 0.8}
    wsum = sum(weights.values())
    regions = []
    for reg, wt in weights.items():
        n = int(total * 0.95 * wt / wsum)
        regions.append(dict(region=reg, skill=None, postings=n, required_in=None))
        for r in skills:
            c = int(n * r["share_pct"] / 100 * rnd.uniform(0.5, 1.6))
            if c:
                regions.append(dict(region=reg, skill=r["skill"], postings=c,
                                    required_in=int(c * r["required_pct"] / 100)))
    regions.append(dict(region="", skill=None, postings=int(total * 0.05), required_in=None))
    return dict(skills=skills, categories=categories, weekly=weekly, pairs=pairs, examples=examples,
                regions=regions)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--catalog", default="stackometer")
    p.add_argument("--out", type=Path, default=None, help="output folder (default site/data)")
    p.add_argument("--sample", action="store_true", help="write made-up data, no Databricks needed")
    p.add_argument("--static-html", type=Path, metavar="INDEX",
                   help="also write the top skills and meta tags into this index.html "
                        "(the deploy does this on its checkout; leave it off locally)")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.sample:
        out = args.out or DEFAULT_OUT / "sample"
        files = shape(sample_rows(date(2026, 12, 6)), datetime(2026, 12, 6, 6, 0, tzinfo=timezone.utc))
        files["meta.json"]["sample"] = True
        write(files, out)
    else:
        export(args.catalog, args.out or DEFAULT_OUT, args.static_html)
    return 0


if __name__ == "__main__":
    sys.exit(main())
