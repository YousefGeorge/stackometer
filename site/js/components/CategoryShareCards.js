// "By category" card at the bottom of the page.
import { html } from "preact";
import { categoryLabel } from "../utils/CategoryLabelsAndFilterOptions.js";
import { formatPercent } from "../utils/NumberFormatting.js";
import { toggleSelection } from "../utils/ToggleSelection.js";
import { ShareBar } from "./ShareBar.js";

export function CategoryShareCards({ data, onPick, active }) {
  const max = Math.max(1, ...data.categories.map((c) => c.share_pct));
  return html`<section class="card">
    <h2>By category</h2>
    <p class="sub">Share of postings that ask for at least one skill of the category (last ${data.meta.window_days} days).</p>
    <div class="cats">${data.categories.map((c) => html`<button class=${`cat${active === c.category ? " sel" : ""}`}
        onClick=${() => onPick(toggleSelection(active, c.category))}>
      <div class="cat-top"><span class="name">${categoryLabel(c.category)}</span><span class="share">${formatPercent(c.share_pct)}</span></div>
      <${ShareBar} width=${(100 * c.share_pct) / max} />
      <div class="top">${(c.top_skills || []).join(" · ")}</div></button>`)}</div>
  </section>`;
}
