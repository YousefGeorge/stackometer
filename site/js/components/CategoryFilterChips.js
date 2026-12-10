// Category filter chips with the number of skills in each.
import { html } from "preact";
import { categoryLabel } from "../utils/CategoryLabelsAndFilterOptions.js";
import { toggleSelection } from "../utils/ToggleSelection.js";

export function CategoryFilterChips({ cats, counts, total, active, onPick }) {
  const chip = (value, label, n) => html`<button class="chip" aria-pressed=${active === value}
    onClick=${() => onPick(toggleSelection(active, value))}>${label}<span class="n">${n}</span></button>`;
  return html`<div class="chips" role="group" aria-label="Category">
    ${chip("", "All", total)}
    ${cats.map((c) => chip(c, categoryLabel(c), counts[c] || 0))}
  </div>`;
}
