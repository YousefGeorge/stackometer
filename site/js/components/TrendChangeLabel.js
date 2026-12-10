import { html } from "preact";

/** Change of the share in percentage points, with an arrow. */
export function TrendChangeLabel({ change, trend }) {
  if (trend === "new") return html`<span class="trend up">new</span>`;
  // No trend without a previous window (gold sets trend NULL then, change_pp is meaningless).
  if (change == null || trend == null) return html`<span class="trend flat">–</span>`;
  if (change >= 1) return html`<span class="trend up">▲ +${change.toFixed(1)} pp</span>`;
  if (change <= -1) return html`<span class="trend down">▼ ${change.toFixed(1)} pp</span>`;
  return html`<span class="trend flat">${change > 0 ? "+" : ""}${change.toFixed(1)} pp</span>`;
}
