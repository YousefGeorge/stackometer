// Horizontal bar chart of the top 10 skills.
import { html } from "preact";
import { useChartJs } from "../features/ChartJsLifecycle.js";
import { defaultChartOptions } from "../utils/ChartDefaultOptions.js";
import { readCssVariable } from "../utils/ThemeColors.js";
import { formatNumber } from "../utils/NumberFormatting.js";
import { ChartCanvasContainer } from "./ChartCanvasContainer.js";

export function TopSkillsBarChart({ rows, onPick, selected, theme, unit }) {
  const top = rows.slice(0, 10);
  const canvas = useChartJs(() => {
    const o = defaultChartOptions();
    o.indexAxis = "y";
    o.scales.y.grid.display = false;
    o.scales.y.ticks.color = readCssVariable("--text");
    o.scales.y.ticks.font = { size: 13, weight: "500" };
    o.scales.x.ticks.callback = (v) => `${v}%`;
    o.plugins.tooltip.callbacks = {
      label: (c) => `${c.raw.toFixed(1)}% of postings (${formatNumber(top[c.dataIndex].count)} ${unit})`,
    };
    o.onClick = (_e, els) => els.length && onPick(top[els[0].index].skill);
    o.onHover = (e, els) => (e.native.target.style.cursor = els.length ? "pointer" : "default");
    const accent = readCssVariable("--accent"), hi = readCssVariable("--accent-2");
    return {
      type: "bar",
      data: { labels: top.map((r) => r.skill),
        datasets: [{ data: top.map((r) => r.share),
          backgroundColor: top.map((r) => (r.skill === selected ? hi : accent)),
          borderRadius: 4, borderSkipped: "start", barPercentage: 0.78, categoryPercentage: 0.9 }] },
      options: o,
    };
  }, [rows, theme, selected]);
  if (!top.length) return html`<p class="empty">No skills match these filters.</p>`;
  return html`<${ChartCanvasContainer} canvas=${canvas} height=${`${top.length * 36 + 40}px`}
    label="Bar chart of the top skills by share of postings" />`;
}
