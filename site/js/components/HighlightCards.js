// The three highlight cards above the charts.
import { html } from "preact";
import { formatPercent } from "../utils/NumberFormatting.js";

const KICKERS = ["Most wanted", "Rising fastest", "Most often a must-have"];

/** Placeholder card when there is no skill to show. */
const EmptyHighlightCard = ({ kicker, note }) => html`<div class="hl muted"><span class="kicker">${kicker}</span>
  <span class="hl-skill">–</span><span class="hl-note">${note}</span></div>`;

/** One clickable card: kicker, skill, value and a note; empty when there is no skill. */
const HighlightCard = ({ kicker, row, value, note, onPick }) => !row
  ? html`<${EmptyHighlightCard} kicker=${kicker} note="Not enough postings yet." />`
  : html`<button class="hl" onClick=${() => onPick(row.skill)}>
    <span class="kicker">${kicker}</span><span class="hl-skill">${row.skill}</span>
    <span class="hl-val">${value}</span><span class="hl-note">${note}</span></button>`;

const maxBy = (rows, key) => (rows.length ? rows.reduce((a, b) => (b[key] > a[key] ? b : a)) : null);

export function HighlightCards({ rows, data, state, onPick }) {
  // Same three cards, empty, so the layout below doesn't jump.
  if (!rows.length) return html`<div class="highlights">${KICKERS.map((k) => html`<${EmptyHighlightCard} kicker=${k} note="No postings for these filters." />`)}</div>`;
  const top = rows[0];
  const riser = maxBy(rows.filter((r) => r.change != null && r.trend), "change");
  const must = maxBy(rows.filter((r) => r.required_pct != null && r.count >= Math.max(3, top.count * 0.1)), "required_pct");
  return html`<div class="highlights">
    <${HighlightCard} kicker=${state ? `Most wanted in ${state}` : KICKERS[0]} row=${top} onPick=${onPick}
      value=${formatPercent(top.share)} note="of postings ask for it" />
    ${riser ? html`<${HighlightCard} kicker=${KICKERS[1]} row=${riser} onPick=${onPick}
      value=${`+${riser.change.toFixed(1)} pp`} note=${`share vs. previous ${data.meta.window_days} days`} />`
      : html`<${EmptyHighlightCard} kicker=${KICKERS[1]} note="Trends appear once there are two windows of data." />`}
    <${HighlightCard} kicker=${KICKERS[2]} row=${must} onPick=${onPick}
      value=${formatPercent(must?.required_pct)} note="of its postings require it" />
  </div>`;
}
