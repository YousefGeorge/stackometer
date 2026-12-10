// One row per skill for the current filters: {skill, category, count, share, change, trend, required_pct}.

const splitRequired = (count, required, req) =>
  req === "required" ? required : req === "nice" ? count - required : count;
const sum = (a, i, j) => a.slice(i, j).reduce((x, y) => x + y, 0);

export function buildSkillRows(data, win, req, state) {
  const cats = Object.fromEntries(data.skills.map((s) => [s.skill, s.category]));
  if (state) return stateRows(data, req, state, cats);
  if (win === "30d") return windowRows(data, req);
  return weeklyRows(data, win === "4w" ? 4 : 12, cats);
}

// One state: last 30 days from regions.json, no trend (no previous window per state).
function stateRows(data, req, state, cats) {
  const total = data.regions.totals[state] || 0;
  return Object.entries(data.regions.skills).flatMap(([skill, byState]) => {
    const [n, required] = byState[state] || [0, 0];
    const count = splitRequired(n, required, req);
    if (!count) return [];
    return [{ skill, category: cats[skill] || "other", count, share: total ? (100 * count) / total : 0,
      change: null, trend: null, required_pct: n ? (100 * required) / n : null }];
  });
}

function windowRows(data, req) {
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

// Weekly windows: sum the last n weeks; compare with the n weeks before when we have them.
function weeklyRows(data, n, cats) {
  const { weeks, totals, skills } = data.weekly;
  const end = weeks.length, start = Math.max(0, end - n), prevStart = start - n;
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

const SORT_BY = {
  postings: (a, b) => b.count - a.count,
  rising: (a, b) => (b.change ?? -1e9) - (a.change ?? -1e9),
  falling: (a, b) => (a.change ?? 1e9) - (b.change ?? 1e9),
  name: (a, b) => a.skill.localeCompare(b.skill),
};

export function rankAndFilterSkillRows(rows, f) {
  const ranked = [...rows].sort((a, b) => b.count - a.count || a.skill.localeCompare(b.skill));
  ranked.forEach((r, i) => (r.rank = i + 1));
  const q = f.q.trim().toLowerCase();
  const out = ranked.filter((r) => (!f.cat || r.category === f.cat) && (!q || r.skill.toLowerCase().includes(q)));
  const by = SORT_BY[f.sort];
  return out.sort((a, b) => by(a, b) || a.rank - b.rank);
}
