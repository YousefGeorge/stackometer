// Stackometer website: Preact + htm from a CDN, no build step.
// Data comes from data/*.json (written by `python -m stackometer.export_site`);
// if those files are missing, the page falls back to data/sample/*.json.
import { html, render, useState, useEffect, useMemo, useRef } from "https://unpkg.com/htm@3.1.1/preact/standalone.module.js";

const CATEGORY_LABELS = {
  programming_language: "Languages", framework: "Frameworks", database: "Databases", cloud: "Cloud",
  devops: "DevOps", data_ai: "Data & AI", os: "Operating systems", networking: "Networking",
  systems_infrastructure: "Systems & Infrastructure", security: "Security", enterprise_software: "Enterprise software", embedded_automation: "Embedded & automation",
  tool: "Tools", methodology: "Methods", other: "Other",
};
const catLabel = (c) => CATEGORY_LABELS[c] || c;
const WINDOWS = { "30d": "Last 30 days", "4w": "Last 4 weeks", "12w": "Last 12 weeks" };
const REQS = { all: "All mentions", required: "Required only", nice: "Nice to have only" };
const SORTS = { postings: "Most postings", rising: "Biggest risers", falling: "Biggest fallers", name: "Name" };
const PAGE = 25;
const fmt = (n) => (n == null ? "–" : Number(n).toLocaleString("en"));
const pct = (n) => (n == null ? "–" : `${Number(n).toFixed(1)}%`);

// ------------------------------------------------------------------ data

async function loadJson(path) {
  const r = await fetch(path, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}
async function loadAll() {
  const map = await loadJson("germany-states.json");
  for (const base of ["data", "data/sample"]) {
    try {
      const [meta, skills, categories, weekly, details] = await Promise.all(
        ["meta", "skills", "categories", "weekly", "details"].map((n) => loadJson(`${base}/${n}.json`)));
      const regions = await loadJson(`${base}/regions.json`).catch(() => ({ totals: {}, unknown: 0, skills: {} }));
      return { meta, skills, categories, weekly, details, regions, map };
    } catch (e) {
      console.info(`No data in ${base}/ (${e.message})`);
    }
  }
  throw new Error("No data found in data/ or data/sample/.");
}

// ------------------------------------------------------------------ URL state

const DEFAULTS = { q: "", cat: "", state: "", win: "30d", req: "all", sort: "postings", skill: "" };
function readUrl() {
  const p = new URLSearchParams(location.search);
  const s = { ...DEFAULTS };
  for (const k of Object.keys(DEFAULTS)) if (p.has(k)) s[k] = p.get(k);
  if (!WINDOWS[s.win]) s.win = DEFAULTS.win;
  if (!REQS[s.req]) s.req = DEFAULTS.req;
  if (!SORTS[s.sort]) s.sort = DEFAULTS.sort;
  return s;
}
function writeUrl(s) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(s)) if (v && v !== DEFAULTS[k]) p.set(k, v);
  const qs = p.toString();
  history.replaceState(null, "", qs ? `?${qs}` : location.pathname);
}

// ------------------------------------------------------------------ rows for the current filters

const splitRequired = (count, required, req) =>
  req === "required" ? required : req === "nice" ? count - required : count;

/** One row per skill: {skill, category, count, share, change, trend, required_pct}. */
function buildRows(data, win, req, state) {
  const cats = Object.fromEntries(data.skills.map((s) => [s.skill, s.category]));
  if (state) {
    // One state: last 30 days from regions.json, no trend (no previous window per state).
    const total = data.regions.totals[state] || 0;
    return Object.entries(data.regions.skills).flatMap(([skill, byState]) => {
      const [n, required] = byState[state] || [0, 0];
      const count = splitRequired(n, required, req);
      if (!count) return [];
      return [{ skill, category: cats[skill] || "other", count, share: total ? (100 * count) / total : 0,
        change: null, trend: null, required_pct: n ? (100 * required) / n : null }];
    });
  }
  if (win === "30d") {
    const total = data.meta.total_postings || 1;
    return data.skills.map((s) => {
      const required = Math.round((s.postings * (s.required_pct ?? 100)) / 100);
      const count = splitRequired(s.postings, required, req);
      return {
        skill: s.skill, category: s.category, count, share: (100 * count) / total,
        change: req === "all" ? s.change_pp : null, trend: req === "all" ? s.trend : null,
        required_pct: s.required_pct,
      };
    });
  }
  // Weekly windows: sum the last N weeks; compare with the N weeks before when we have them.
  const n = win === "4w" ? 4 : 12;
  const { weeks, totals, skills } = data.weekly;
  const end = weeks.length, start = Math.max(0, end - n), prevStart = start - n;
  const sum = (a, i, j) => a.slice(i, j).reduce((x, y) => x + y, 0);
  const total = sum(totals, start, end) || 1;
  const prevTotal = prevStart >= 0 ? sum(totals, prevStart, start) : 0;
  return Object.entries(skills).map(([skill, arr]) => {
    const count = sum(arr, start, end);
    const share = (100 * count) / total;
    let change = null, trend = null;
    if (prevTotal) {
      const prev = sum(arr, prevStart, start);
      change = Math.round((share - (100 * prev) / prevTotal) * 10) / 10;
      trend = prev === 0 ? "new" : change >= 1 ? "rising" : change <= -1 ? "falling" : "stable";
    }
    return { skill, category: cats[skill] || "other", count, share, change, trend, required_pct: null };
  }).filter((r) => r.count > 0);
}

function rankAndFilter(rows, f) {
  const ranked = [...rows].sort((a, b) => b.count - a.count || a.skill.localeCompare(b.skill));
  ranked.forEach((r, i) => (r.rank = i + 1));
  const q = f.q.trim().toLowerCase();
  const out = ranked.filter((r) => (!f.cat || r.category === f.cat) && (!q || r.skill.toLowerCase().includes(q)));
  const by = {
    postings: (a, b) => b.count - a.count,
    rising: (a, b) => (b.change ?? -1e9) - (a.change ?? -1e9),
    falling: (a, b) => (a.change ?? 1e9) - (b.change ?? 1e9),
    name: (a, b) => a.skill.localeCompare(b.skill),
  }[f.sort];
  return out.sort((a, b) => by(a, b) || a.rank - b.rank);
}

// ------------------------------------------------------------------ colors & charts

const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const hexToRgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
/** Sequential scale through three stops: --seq-0 (low), --seq-mid, --seq-1 (high). */
function seqColor(t) {
  t = Math.max(0, Math.min(1, t));
  const [from, to, u] = t < 0.5 ? ["--seq-0", "--seq-mid", t * 2] : ["--seq-mid", "--seq-1", t * 2 - 1];
  const a = hexToRgb(cssVar(from)), b = hexToRgb(cssVar(to));
  return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * u)).join(",")})`;
}

function useChart(makeConfig, deps) {
  const canvas = useRef(null);
  useEffect(() => {
    if (!canvas.current || !window.Chart) return;
    const chart = new window.Chart(canvas.current, makeConfig());
    return () => chart.destroy();
  }, deps);
  return canvas;
}

function baseOptions() {
  const text = cssVar("--text-2"), grid = cssVar("--grid");
  return {
    responsive: true, maintainAspectRatio: false, animation: false,
    plugins: { legend: { display: false }, tooltip: { displayColors: false, padding: 10, cornerRadius: 8 } },
    scales: {
      x: { grid: { color: grid }, border: { display: false }, ticks: { color: text } },
      y: { grid: { color: grid }, border: { display: false }, ticks: { color: text } },
    },
  };
}

function TopChart({ rows, onPick, selected, theme, unit }) {
  const top = rows.slice(0, 10);
  const canvas = useChart(() => {
    const o = baseOptions();
    o.indexAxis = "y";
    o.scales.y.grid.display = false;
    o.scales.y.ticks.color = cssVar("--text");
    o.scales.y.ticks.font = { size: 13, weight: "500" };
    o.scales.x.ticks.callback = (v) => `${v}%`;
    o.plugins.tooltip.callbacks = {
      label: (c) => `${c.raw.toFixed(1)}% of postings (${fmt(top[c.dataIndex].count)} ${unit})`,
    };
    o.onClick = (_e, els) => els.length && onPick(top[els[0].index].skill);
    o.onHover = (e, els) => (e.native.target.style.cursor = els.length ? "pointer" : "default");
    const accent = cssVar("--accent"), hi = cssVar("--accent-2");
    return {
      type: "bar",
      data: { labels: top.map((r) => r.skill),
        datasets: [{ data: top.map((r) => r.share),
          backgroundColor: top.map((r) => (r.skill === selected ? hi : accent)),
          borderRadius: 4, borderSkipped: "start", barPercentage: 0.78, categoryPercentage: 0.9 }] },
      options: o,
    };
  }, [rows, theme, selected]);
  if (!top.length) return html`<p class="empty">No skills match these filters.</p>`;  // eslint-disable-line
  return html`<div class="chart-box" style=${{ height: `${top.length * 36 + 40}px` }}>
    <canvas ref=${canvas} role="img" aria-label="Bar chart of the top skills by share of postings"></canvas></div>`;
}

function WeeklyChart({ data, skill, theme }) {
  const { weeks, totals, complete } = data.weekly;
  const arr = data.weekly.skills[skill] || [];
  const shares = arr.map((v, i) => (totals[i] ? (100 * v) / totals[i] : null));
  const canvas = useChart(() => {
    const o = baseOptions();
    o.scales.y.beginAtZero = true;
    o.scales.y.ticks.callback = (v) => `${v}%`;
    o.scales.x.grid.display = false;
    o.interaction = { mode: "index", intersect: false };
    o.plugins.tooltip.callbacks = {
      title: (c) => `Week of ${weeks[c[0].dataIndex]}${complete[c[0].dataIndex] ? "" : " (so far)"}`,
      label: (c) => `${c.raw.toFixed(1)}% of postings (${fmt(arr[c.dataIndex])} of ${fmt(totals[c.dataIndex])})`,
    };
    const accent = cssVar("--accent");
    return {
      type: "line",
      data: { labels: weeks.map((w) => w.slice(5)),
        datasets: [{ data: shares, borderColor: accent, backgroundColor: accent, borderWidth: 2,
          pointRadius: 4, pointHoverRadius: 6, tension: 0.25,
          segment: { borderDash: (c) => (complete[c.p1DataIndex] ? undefined : [5, 4]) } }] },
      options: o,
    };
  }, [skill, theme]);
  if (!arr.length) return html`<p class="empty">No weekly data for this skill.</p>`;
  return html`<div class="chart-box" style=${{ height: "220px" }}>
    <canvas ref=${canvas} role="img" aria-label=${`Weekly share of postings that ask for ${skill}`}></canvas></div>`;
}

// ------------------------------------------------------------------ map

function GermanyMap({ data, state, skill, onPick, theme }) {
  const { totals, skills, unknown } = data.regions;
  const hasData = Object.keys(totals).length > 0;
  const bySkill = skill ? skills[skill] || {} : null;
  // Value per state: share of its postings asking for the selected skill, else number of postings.
  const value = (name) => {
    const t = totals[name] || 0;
    if (!bySkill) return t || null;
    return t ? (100 * ((bySkill[name] || [0])[0])) / t : null;
  };
  const vals = data.map.states.map((s) => value(s.name)).filter((v) => v != null);
  const max = Math.max(...vals, 0), min = Math.min(...vals, max);
  const label = (v) => (v == null ? "no data" : bySkill ? `${v.toFixed(1)}% of postings` : `${fmt(v)} postings`);
  const [hover, setHover] = useState(null);
  const shown = hover || state;
  void theme;  // colors come from CSS variables; re-render on theme change
  return html`<div class="map-wrap">
    <div class="map-holder"><svg viewBox=${`0 0 ${data.map.width} ${data.map.height}`} class="map" role="group"
      aria-label="Map of Germany by state">
      ${[...data.map.states].sort((a, b) => (a.name === state) - (b.name === state)).map((s) => {
        const v = value(s.name);
        const fill = !hasData || v == null ? cssVar("--map-empty") : seqColor(max > min ? (v - min) / (max - min) : 1);
        return html`<path d=${s.d} fill=${fill} class=${`state${state === s.name ? " sel" : ""}`}
          tabindex="0" role="button" aria-pressed=${state === s.name} aria-label=${`${s.name}: ${label(v)}`}
          onClick=${() => onPick(state === s.name ? "" : s.name)}
          onKeyDown=${(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onPick(state === s.name ? "" : s.name))}
          onMouseEnter=${() => setHover(s.name)} onMouseLeave=${() => setHover(null)}>
          <title>${s.name}: ${label(v)}</title></path>`;
      })}
    </svg></div>
    <div class="map-info">
      ${hasData ? html`
        <div class="map-readout">
          <div class="map-name">${shown || "All of Germany"}</div>
          <div class="map-val">${shown ? label(value(shown)) : `${fmt(Object.values(totals).reduce((a, b) => a + b, 0))} postings with a known state`}</div>
        </div>
        <div class="legend">
          <span>${bySkill ? `${min.toFixed(0)}%` : fmt(min)}</span>
          <span class="ramp"></span>
          <span>${bySkill ? `${max.toFixed(0)}%` : fmt(max)}</span>
        </div>
        <p class="sub">${bySkill ? `Share of each state's postings that ask for ${skill}.` : "Postings per state."}
          ${" "}Click a state to filter.${unknown ? ` ${fmt(unknown)} postings have no state.` : ""}</p>
        ${state && html`<button class="btn" onClick=${() => onPick("")}>Show all of Germany</button>`}`
      : html`<p class="sub">State data starts with the next daily run. Postings fetched before that have no state yet.</p>`}
    </div>
  </div>`;
}

// ------------------------------------------------------------------ components

function Trend({ change, trend }) {
  if (trend === "new") return html`<span class="trend up">new</span>`;
  // No trend without a previous window (gold sets trend NULL then, change_pp is meaningless).
  if (change == null || trend == null) return html`<span class="trend flat">–</span>`;
  if (change >= 1) return html`<span class="trend up">▲ +${change.toFixed(1)} pp</span>`;
  if (change <= -1) return html`<span class="trend down">▼ ${change.toFixed(1)} pp</span>`;
  return html`<span class="trend flat">${change > 0 ? "+" : ""}${change.toFixed(1)} pp</span>`;
}

function Highlights({ rows, data, state, onPick }) {
  if (!rows.length) {
    // Same three cards, empty, so the layout below doesn't jump.
    return html`<div class="highlights">${["Most wanted", "Rising fastest", "Most often a must-have"].map((k) =>
      html`<div class="hl muted"><span class="kicker">${k}</span><span class="hl-skill">–</span>
        <span class="hl-note">No postings for these filters.</span></div>`)}</div>`;
  }
  const top = rows[0];
  const withTrend = rows.filter((r) => r.change != null && r.trend);
  const riser = withTrend.length ? withTrend.reduce((a, b) => (b.change > a.change ? b : a)) : null;
  const solid = rows.filter((r) => r.required_pct != null && r.count >= Math.max(3, rows[0].count * 0.1));
  const must = solid.length ? solid.reduce((a, b) => (b.required_pct > a.required_pct ? b : a)) : null;
  const empty = (kicker, note) => html`<div class="hl muted"><span class="kicker">${kicker}</span>
    <span class="hl-skill">–</span><span class="hl-note">${note}</span></div>`;
  const card = (kicker, r, value, note) => !r ? empty(kicker, "Not enough postings yet.") : html`<button class="hl" onClick=${() => onPick(r.skill)}>
    <span class="kicker">${kicker}</span><span class="hl-skill">${r.skill}</span>
    <span class="hl-val">${value}</span><span class="hl-note">${note}</span></button>`;
  return html`<div class="highlights">
    ${card(state ? `Most wanted in ${state}` : "Most wanted", top, pct(top.share), `of postings ask for it`)}
    ${riser ? card("Rising fastest", riser, `+${riser.change.toFixed(1)} pp`, `share vs. previous ${data.meta.window_days} days`)
      : empty("Rising fastest", "Trends appear once there are two windows of data.")}
    ${card("Most often a must-have", must, pct(must?.required_pct), "of its postings require it")}
  </div>`;
}

function Detail({ data, skill, rows, onPick, onClose, theme }) {
  const s = data.skills.find((x) => x.skill === skill);
  const d = data.details[skill] || { pairs: [], examples: [] };
  const row = rows.find((r) => r.skill === skill);
  const ref = useRef(null);
  useEffect(() => ref.current && ref.current.scrollIntoView({ behavior: "smooth", block: "nearest" }), [skill]);
  return html`<section class="card detail" ref=${ref} aria-label=${`Details for ${skill}`}>
    <div class="detail-head">
      <div><span class="kicker">${catLabel(s ? s.category : row?.category)}</span><h2>${skill}</h2></div>
      <button class="icon-btn" onClick=${onClose} aria-label="Close details">✕</button>
    </div>
    ${s && html`<div class="kv">
      <div><b>#${s.rank}</b><span>rank</span></div>
      <div><b>${pct(s.share_pct)}</b><span>of postings (${fmt(s.postings)})</span></div>
      <div><b>${pct(s.required_pct)}</b><span>require it</span></div>
      <div><b><${Trend} change=${s.change_pp} trend=${s.trend} /></b><span>vs. previous ${data.meta.window_days} days</span></div>
    </div>`}
    <div class="grid2">
      <div>
        <h3>Weekly share of postings</h3>
        <${WeeklyChart} data=${data} skill=${skill} theme=${theme} />
        <p class="sub">Dashed: the current week, still in progress.</p>
      </div>
      <div>
        <h3>Often asked for together</h3>
        ${d.pairs.length ? html`<ul class="pairs">${d.pairs.map(([other, n]) => {
          const p = s ? (100 * n) / s.postings : 0;
          return html`<li>
            <button onClick=${() => onPick(other)} title=${`Show ${other}`}>${other}</button>
            <div class="bar" title=${`${p.toFixed(0)}% of ${skill} postings`}><span style=${{ width: `${Math.min(100, p)}%` }}></span></div>
            <span class="num">${p.toFixed(0)}%</span></li>`;
        })}</ul><p class="sub">Share of ${skill} postings that also ask for the skill.</p>`
          : html`<p class="empty">Not enough postings for this skill.</p>`}
      </div>
    </div>
    ${d.examples.length > 0 && html`<h3>Recent postings</h3><ul class="examples">${d.examples.map((e) => html`<li>
      <a href=${e.url} target="_blank" rel="noopener">${e.title}</a>
      <div class="meta">${[e.city, e.day].filter(Boolean).join(" · ")}</div></li>`)}</ul>`}
  </section>`;
}

function Categories({ data, onPick, active }) {
  const max = Math.max(1, ...data.categories.map((c) => c.share_pct));
  return html`<section class="card">
    <h2>By category</h2>
    <p class="sub">Share of postings that ask for at least one skill of the category (last ${data.meta.window_days} days).</p>
    <div class="cats">${data.categories.map((c) => html`<button class=${`cat${active === c.category ? " sel" : ""}`}
        onClick=${() => onPick(active === c.category ? "" : c.category)}>
      <div class="cat-top"><span class="name">${catLabel(c.category)}</span><span class="share">${pct(c.share_pct)}</span></div>
      <div class="bar"><span style=${{ width: `${(100 * c.share_pct) / max}%` }}></span></div>
      <div class="top">${(c.top_skills || []).join(" · ")}</div></button>`)}</div>
  </section>`;
}

function App({ data }) {
  const [f, setF] = useState(readUrl);
  const [shown, setShown] = useState(PAGE);
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || "");
  const set = (patch) => setF((old) => ({ ...old, ...patch }));
  useEffect(() => writeUrl(f), [f]);
  useEffect(() => setShown(PAGE), [f.q, f.cat, f.state, f.win, f.req, f.sort]);
  useEffect(() => {
    const mq = matchMedia("(prefers-color-scheme: dark)");
    // Following the OS theme: bump the key so the charts redraw with the new colors.
    const h = () => setTheme((t) => (t === "light" || t === "dark" ? t : `auto-${Date.now()}`));
    mq.addEventListener("change", h);
    return () => mq.removeEventListener("change", h);
  }, []);
  const effectiveDark = theme === "dark" || (!["light", "dark"].includes(theme) && matchMedia("(prefers-color-scheme: dark)").matches);
  const toggleTheme = () => {
    const next = effectiveDark ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("theme", next); } catch (e) {}
    setTheme(next);
  };
  const themeKey = theme + effectiveDark;

  const state = data.map.states.some((s) => s.name === f.state) ? f.state : "";
  const stateEmpty = state && !data.regions.totals[state];
  const win = state ? "30d" : f.win;
  const weeklyWin = win !== "30d";
  const req = weeklyWin ? "all" : f.req;
  const all = useMemo(() => buildRows(data, win, req, state), [data, win, req, state]);
  const rows = useMemo(() => rankAndFilter(all, f), [all, f.q, f.cat, f.sort]);
  const chartRows = useMemo(() => [...rows].sort((a, b) => b.count - a.count), [rows]);
  const catCounts = useMemo(() => {
    const m = {};
    for (const r of all) m[r.category] = (m[r.category] || 0) + 1;
    return m;
  }, [all]);
  // All categories always, so the chip row keeps its size when a filter empties some.
  const cats = data.categories.map((c) => c.category);
  const maxShare = Math.max(1, ...rows.map((r) => r.share));
  const m = data.meta;
  const updated = m.generated_at ? new Date(m.generated_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : "–";
  const unit = req === "required" ? "require it" : req === "nice" ? "list it as nice to have" : "postings";
  const pick = (skill) => set({ skill: f.skill === skill ? "" : skill });
  const where = state || "Germany";
  const headline = f.cat ? `Top ${catLabel(f.cat).toLowerCase()} in ${where}` : `Top IT skills in ${where}`;
  const postingsHere = state ? data.regions.totals[state] : m.total_postings;

  return html`
  <header class="hero">
    <div class="wrap">
      <div class="brand">
        <div class="logo"><span class="mark" aria-hidden="true"><i></i><i></i><i></i></span>Stackometer</div>
        <button class="icon-btn ghost" onClick=${toggleTheme} aria-label="Toggle dark mode">${effectiveDark ? "☀ Light" : "☾ Dark"}</button>
      </div>
      <h1>What German tech jobs <em>ask for</em> right now</h1>
      <p class="lede">Every IT posting on the Bundesagentur für Arbeit job board, read daily by a language model and counted by skill.</p>
      ${m.sample && html`<p class="banner">Showing <b>sample data</b>. Run <code>python -m stackometer.export_site</code> to load the real numbers.</p>`}
      <div class="stats">
        <div class="stat"><div class="v">${fmt(m.total_postings)}</div><div class="l">postings analysed</div></div>
        <div class="stat"><div class="v">${fmt(m.skills_count)}</div><div class="l">skills tracked</div></div>
        <div class="stat"><div class="v">${m.window_days} days</div><div class="l">up to ${m.as_of || "–"}</div></div>
        <div class="stat"><div class="v">${m.generated_at ? m.generated_at.slice(0, 10) : "–"}</div><div class="l">last updated</div></div>
      </div>
    </div>
  </header>

  <main class="wrap">
    <div class="controls" role="search">
      <input type="search" placeholder="Search a skill, e.g. Python" value=${f.q} aria-label="Search skills"
        onInput=${(e) => set({ q: e.target.value })} />
      <select aria-label="Time window" value=${win} disabled=${!!state} title=${state ? "States use the last 30 days" : ""}
        onChange=${(e) => set({ win: e.target.value })}>
        ${Object.entries(WINDOWS).map(([k, v]) => html`<option value=${k}>${v}</option>`)}</select>
      <select aria-label="Required or nice to have" value=${req} disabled=${weeklyWin}
        title=${weeklyWin ? "Only available for the 30-day window" : ""}
        onChange=${(e) => set({ req: e.target.value })}>
        ${Object.entries(REQS).map(([k, v]) => html`<option value=${k}>${v}</option>`)}</select>
      <select aria-label="Sort" value=${f.sort} onChange=${(e) => set({ sort: e.target.value })}>
        ${Object.entries(SORTS).map(([k, v]) => html`<option value=${k}>${v}</option>`)}</select>
    </div>
    <div class="chips" role="group" aria-label="Category">
      <button class="chip" aria-pressed=${!f.cat} onClick=${() => set({ cat: "" })}>All<span class="n">${all.length}</span></button>
      ${cats.map((c) => html`<button class="chip" aria-pressed=${f.cat === c} onClick=${() => set({ cat: f.cat === c ? "" : c })}>
        ${catLabel(c)}<span class="n">${catCounts[c] || 0}</span></button>`)}
    </div>

    <${Highlights} rows=${chartRows} data=${data} state=${state} onPick=${pick} />

    ${f.skill && html`<${Detail} data=${data} skill=${f.skill} rows=${all} theme=${themeKey}
      onPick=${(s) => set({ skill: s })} onClose=${() => set({ skill: "" })} />`}

    <div class="split">
      <section class="card map-card">
        <h2>${f.skill ? `Where ${f.skill} is asked for` : "Where the jobs are"}</h2>
        <${GermanyMap} data=${data} state=${state} skill=${f.skill} theme=${themeKey}
          onPick=${(s) => set({ state: s })} />
      </section>
      <section class="card">
        <h2>${headline}</h2>
        <p class="sub">Share of ${req === "all" ? "" : req === "required" ? "postings that require it, of all " : "postings that list it as nice to have, of all "}${fmt(postingsHere)} postings${state ? ` in ${state}` : ""}, ${WINDOWS[win].toLowerCase()}. Click a bar for details.</p>
        ${stateEmpty && html`<p class="notice"><b>No postings with state data for ${state} yet.</b>
      ${" "}${Object.keys(data.regions.totals).length ? "None of the postings in the window are located there."
        : "States are recorded from the next daily run on, so the numbers per state start filling up then."}
      ${" "}<button class="link" onClick=${() => set({ state: "" })}>Show all of Germany</button></p>`}
        ${!stateEmpty && html`<${TopChart} rows=${chartRows} onPick=${pick} selected=${f.skill} theme=${themeKey} unit=${unit} />`}
      </section>
    </div>

    <section class=${`card table-card${rows.length ? "" : " is-empty"}`}>
      <h2>All skills <span class="badge">${rows.length}</span></h2>
      ${rows.length ? html`<div class="table-scroll"><table class="skills">
        <thead><tr>
          <th class="num">#</th><th>Skill</th><th class="hide-sm">Category</th>
          <th class="num">Postings</th><th class="hide-sm" style=${{ width: "22%" }}>Share</th><th class="num">Share</th>
          <th class="num hide-sm">Required</th><th class="num">Trend</th>
        </tr></thead>
        <tbody>${rows.slice(0, shown).map((r) => html`<tr class=${`row${f.skill === r.skill ? " sel" : ""}`}
            onClick=${() => pick(r.skill)} tabindex="0" onKeyDown=${(e) => e.key === "Enter" && pick(r.skill)}>
          <td class="num"><span class=${`rank${r.rank <= 3 ? ` r${r.rank}` : ""}`}>${r.rank}</span></td><td class="skill">${r.skill}</td>
          <td class="hide-sm"><span class="badge">${catLabel(r.category)}</span></td>
          <td class="num">${fmt(r.count)}</td>
          <td class="hide-sm"><div class="bar"><span style=${{ width: `${(100 * r.share) / maxShare}%` }}></span></div></td>
          <td class="num">${pct(r.share)}</td>
          <td class="num hide-sm">${pct(r.required_pct)}</td>
          <td class="num"><${Trend} change=${r.change} trend=${r.trend} /></td>
        </tr>`)}</tbody></table></div>
        ${rows.length > shown && html`<div class="more"><button class="btn" onClick=${() => setShown(shown + 50)}>
          Show more (${rows.length - shown} left)</button></div>`}`
        : html`<p class="empty">No skills match these filters.</p>`}
      <p class="sub">Trend: change of the share in percentage points (pp) against the ${weeklyWin ? "same number of weeks before" : `previous ${m.window_days} days`}${state ? " (not available per state)" : ""}.</p>
    </section>

    <${Categories} data=${data} active=${f.cat} onPick=${(c) => set({ cat: c, skill: "" })} />
  </main>

  <footer class="wrap">
    <p><b>About the data.</b> Job postings for IT jobs in Germany from the job search of the
      ${" "}<a href="https://www.arbeitsagentur.de/jobsuche/" target="_blank" rel="noopener">Bundesagentur für Arbeit</a>,
      fetched daily. A language model extracts the skills of each posting; a posting counts on the day it was published
      and in the state of its first work location. Shares are the percentage of postings in the window that ask for the skill.</p>
    <p>${fmt(m.total_postings)} postings from ${m.as_of ? `the ${m.window_days} days up to ${m.as_of}` : "–"} · updated ${updated} ·
      ${" "}Map: <a href="https://github.com/isellsoap/deutschlandGeoJSON" target="_blank" rel="noopener">deutschlandGeoJSON</a> ·
      ${" "}<a href="https://github.com/YousefGeorge/stackometer" target="_blank" rel="noopener">Source on GitHub</a></p>
  </footer>`;
}

loadAll()
  .then((data) => { const root = document.getElementById("app"); root.textContent = ""; render(html`<${App} data=${data} />`, root); })
  .catch((e) => {
    document.getElementById("app").innerHTML = `<p class="loading">Could not load the data: ${e.message}</p>`;
  });
