// "All skills" table with paging.
import { html, useState, useEffect } from "preact";
import { SKILLS_TABLE_PAGE_SIZE, categoryLabel } from "../utils/CategoryLabelsAndFilterOptions.js";
import { formatNumber, formatPercent } from "../utils/NumberFormatting.js";
import { ShareBar } from "./ShareBar.js";
import { TrendChangeLabel } from "./TrendChangeLabel.js";

export function AllSkillsTable({ rows, selected, onPick, resetKey, footnote }) {
  const [shown, setShown] = useState(SKILLS_TABLE_PAGE_SIZE);
  useEffect(() => setShown(SKILLS_TABLE_PAGE_SIZE), [resetKey]);
  const maxShare = Math.max(1, ...rows.map((r) => r.share));
  return html`<section class=${`card table-card${rows.length ? "" : " is-empty"}`}>
    <h2>All skills <span class="badge">${rows.length}</span></h2>
    ${rows.length ? html`<div class="table-scroll"><table class="skills">
      <thead><tr>
        <th class="num">#</th><th>Skill</th><th class="hide-sm">Category</th>
        <th class="num">Postings</th><th class="hide-sm" style=${{ width: "22%" }}>Share</th><th class="num">Share</th>
        <th class="num hide-sm">Required</th><th class="num">Trend</th>
      </tr></thead>
      <tbody>${rows.slice(0, shown).map((r) => html`<tr class=${`row${selected === r.skill ? " sel" : ""}`}
          onClick=${() => onPick(r.skill)} tabindex="0" onKeyDown=${(e) => e.key === "Enter" && onPick(r.skill)}>
        <td class="num"><span class=${`rank${r.rank <= 3 ? ` r${r.rank}` : ""}`}>${r.rank}</span></td><td class="skill">${r.skill}</td>
        <td class="hide-sm"><span class="badge">${categoryLabel(r.category)}</span></td>
        <td class="num">${formatNumber(r.count)}</td>
        <td class="hide-sm"><${ShareBar} width=${(100 * r.share) / maxShare} /></td>
        <td class="num">${formatPercent(r.share)}</td>
        <td class="num hide-sm">${formatPercent(r.required_pct)}</td>
        <td class="num"><${TrendChangeLabel} change=${r.change} trend=${r.trend} /></td>
      </tr>`)}</tbody></table></div>
      ${rows.length > shown && html`<div class="more"><button class="btn" onClick=${() => setShown(shown + 50)}>
        Show more (${rows.length - shown} left)</button></div>`}`
      : html`<p class="empty">No skills match these filters.</p>`}
    <p class="sub">${footnote}</p>
  </section>`;
}
