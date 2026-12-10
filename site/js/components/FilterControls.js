// Search box and the window / requirement / sort selects.
import { html } from "preact";
import { TIME_WINDOW_OPTIONS, REQUIREMENT_OPTIONS, SORT_OPTIONS } from "../utils/CategoryLabelsAndFilterOptions.js";

/** <select> from an {value: label} object. */
const LabeledOptionSelect = ({ label, value, options, onChange, disabled = false, title }) =>
  html`<select aria-label=${label} value=${value} disabled=${disabled} title=${title}
    onChange=${(e) => onChange(e.target.value)}>
    ${Object.entries(options).map(([k, v]) => html`<option value=${k}>${v}</option>`)}</select>`;

export function FilterControls({ f, set, win, req, state, weeklyWin }) {
  return html`<div class="controls" role="search">
    <input type="search" placeholder="Search a skill, e.g. Python" value=${f.q} aria-label="Search skills"
      onInput=${(e) => set({ q: e.target.value })} />
    <${LabeledOptionSelect} label="Time window" value=${win} options=${TIME_WINDOW_OPTIONS} onChange=${(v) => set({ win: v })}
      disabled=${!!state} title=${state ? "States use the last 30 days" : ""} />
    <${LabeledOptionSelect} label="Required or nice to have" value=${req} options=${REQUIREMENT_OPTIONS} onChange=${(v) => set({ req: v })}
      disabled=${weeklyWin} title=${weeklyWin ? "Only available for the 30-day window" : ""} />
    <${LabeledOptionSelect} label="Sort" value=${f.sort} options=${SORT_OPTIONS} onChange=${(v) => set({ sort: v })} />
  </div>`;
}
