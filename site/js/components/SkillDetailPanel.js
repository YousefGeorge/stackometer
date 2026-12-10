// Detail card for the selected skill: key numbers, weekly chart, related skills, recent postings.
import { html, useEffect, useRef } from "preact";
import { useChartJs } from "../features/ChartJsLifecycle.js";
import { categoryLabel } from "../utils/CategoryLabelsAndFilterOptions.js";
import { defaultChartOptions } from "../utils/ChartDefaultOptions.js";
import { formatNumber, formatPercent } from "../utils/NumberFormatting.js";
import { readCssVariable } from "../utils/ThemeColors.js";
import { ChartCanvasContainer } from "./ChartCanvasContainer.js";
import { ShareBar } from "./ShareBar.js";
import { TrendChangeLabel } from "./TrendChangeLabel.js";

export function SkillDetailPanel({ data, skill, rows, onPick, onClose, theme }) {
  const s = data.skills.find((x) => x.skill === skill);
  const d = data.details[skill] || { pairs: [], examples: [] };
  const row = rows.find((r) => r.skill === skill);
  const ref = useRef(null);
  useEffect(() => ref.current && ref.current.scrollIntoView({ behavior: "smooth", block: "nearest" }), [skill]);
  return html`<section class="card detail" ref=${ref} aria-label=${`Details for ${skill}`}>
    <div class="detail-head">
      <div><span class="kicker">${categoryLabel(s ? s.category : row?.category)}</span><h2>${skill}</h2></div>
      <button class="icon-btn" onClick=${onClose} aria-label="Close details">✕</button>
    </div>
    ${s && html`<div class="kv">
      <div><b>#${s.rank}</b><span>rank</span></div>
      <div><b>${formatPercent(s.share_pct)}</b><span>of postings (${formatNumber(s.postings)})</span></div>
      <div><b>${formatPercent(s.required_pct)}</b><span>require it</span></div>
      <div><b><${TrendChangeLabel} change=${s.change_pp} trend=${s.trend} /></b><span>vs. previous ${data.meta.window_days} days</span></div>
    </div>`}
    <div class="grid2">
      <div>
        <h3>Weekly share of postings</h3>
        <${WeeklyShareLineChart} data=${data} skill=${skill} theme=${theme} />
        <p class="sub">Dashed: the current week, still in progress.</p>
      </div>
      <div>
        <h3>Often asked for together</h3>
        ${d.pairs.length ? html`<ul class="pairs">${d.pairs.map(([other, n]) => {
          const p = s ? (100 * n) / s.postings : 0;
          return html`<li>
            <button onClick=${() => onPick(other)} title=${`Show ${other}`}>${other}</button>
            <${ShareBar} width=${Math.min(100, p)} title=${`${p.toFixed(0)}% of ${skill} postings`} />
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

/** Line chart of the skill's weekly share of postings; the running week is dashed. */
function WeeklyShareLineChart({ data, skill, theme }) {
  const { weeks, totals, complete } = data.weekly;
  const arr = data.weekly.skills[skill] || [];
  const shares = arr.map((v, i) => (totals[i] ? (100 * v) / totals[i] : null));
  const canvas = useChartJs(() => {
    const o = defaultChartOptions();
    o.scales.y.beginAtZero = true;
    o.scales.y.ticks.callback = (v) => `${v}%`;
    o.scales.x.grid.display = false;
    o.interaction = { mode: "index", intersect: false };
    o.plugins.tooltip.callbacks = {
      title: (c) => `Week of ${weeks[c[0].dataIndex]}${complete[c[0].dataIndex] ? "" : " (so far)"}`,
      label: (c) => `${c.raw.toFixed(1)}% of postings (${formatNumber(arr[c.dataIndex])} of ${formatNumber(totals[c.dataIndex])})`,
    };
    const accent = readCssVariable("--accent");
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
  return html`<${ChartCanvasContainer} canvas=${canvas} height="220px" label=${`Weekly share of postings that ask for ${skill}`} />`;
}
