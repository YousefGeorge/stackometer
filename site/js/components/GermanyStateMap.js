// SVG map of Germany, colored by postings per state or by the selected skill's share.
import { html, useState } from "preact";
import { readCssVariable, sequentialMapColor } from "../utils/ThemeColors.js";
import { formatNumber } from "../utils/NumberFormatting.js";
import { toggleSelection } from "../utils/ToggleSelection.js";

export function GermanyStateMap({ data, state, skill, onPick, theme }) {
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
  const label = (v) => (v == null ? "no data" : bySkill ? `${v.toFixed(1)}% of postings` : `${formatNumber(v)} postings`);
  const [hover, setHover] = useState(null);
  const shown = hover || state;
  void theme;  // colors come from CSS variables; re-render on theme change
  // Clicking empty map area or pressing Escape clears the selected state; state paths toggle themselves.
  const clearOnEmpty = (e) => state && !e.target.closest("path.state") && onPick("");
  const clearOnEscape = (e) => state && e.key === "Escape" && onPick("");
  return html`<div class="map-wrap">
    <div class="map-holder" onClick=${clearOnEmpty} onKeyDown=${clearOnEscape}><svg viewBox=${`0 0 ${data.map.width} ${data.map.height}`} class="map" role="group"
      aria-label="Map of Germany by state">
      ${[...data.map.states].sort((a, b) => (a.name === state) - (b.name === state)).map((s) => {
        const v = value(s.name);
        const fill = !hasData || v == null ? readCssVariable("--map-empty") : sequentialMapColor(max > min ? (v - min) / (max - min) : 1);
        const pick = () => onPick(toggleSelection(state, s.name));
        return html`<path d=${s.d} fill=${fill} class=${`state${state === s.name ? " sel" : ""}`}
          tabindex="0" role="button" aria-pressed=${state === s.name} aria-label=${`${s.name}: ${label(v)}`}
          onClick=${pick}
          onKeyDown=${(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), pick())}
          onMouseEnter=${() => setHover(s.name)} onMouseLeave=${() => setHover(null)}>
          <title>${s.name}: ${label(v)}</title></path>`;
      })}
    </svg></div>
    <div class="map-info">
      ${hasData ? html`
        <div class="map-readout">
          <div class="map-name">${shown || "All of Germany"}</div>
          <div class="map-val">${shown ? label(value(shown)) : `${formatNumber(Object.values(totals).reduce((a, b) => a + b, 0))} postings with a known state`}</div>
        </div>
        <div class="legend">
          <span>${bySkill ? `${min.toFixed(0)}%` : formatNumber(min)}</span>
          <span class="ramp"></span>
          <span>${bySkill ? `${max.toFixed(0)}%` : formatNumber(max)}</span>
        </div>
        <p class="sub">${bySkill ? `Share of each state's postings that ask for ${skill}.` : "Postings per state."}
          ${" "}Click a state to filter.${unknown ? ` ${formatNumber(unknown)} postings have no state.` : ""}</p>
        ${state && html`<button class="btn" onClick=${() => onPick("")}>Show all of Germany</button>`}`
      : html`<p class="sub">State data starts with the next daily run. Postings fetched before that have no state yet.</p>`}
    </div>
  </div>`;
}
