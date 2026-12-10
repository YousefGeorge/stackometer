// Page header with the stats and the theme toggle.
import { html } from "preact";
import { formatNumber } from "../utils/NumberFormatting.js";

export function PageHeader({ meta: m, theme }) {
  return html`<header class="hero">
    <div class="wrap">
      <div class="brand">
        <div class="logo"><span class="mark" aria-hidden="true"><i></i><i></i><i></i></span>Stackometer</div>
        <button class="icon-btn ghost" onClick=${theme.toggle} aria-label="Toggle dark mode">${theme.dark ? "☀ Light" : "☾ Dark"}</button>
      </div>
      <h1>What German tech jobs <em>ask for</em> right now</h1>
      <p class="lede">Every IT posting on the Bundesagentur für Arbeit job board, read daily by a language model and counted by skill.</p>
      ${m.sample && html`<p class="banner">Showing <b>sample data</b>. Run <code>python -m stackometer.export_site</code> to load the real numbers.</p>`}
      <div class="stats">
        <div class="stat"><div class="v">${formatNumber(m.total_postings)}</div><div class="l">postings analysed</div></div>
        <div class="stat"><div class="v">${formatNumber(m.skills_count)}</div><div class="l">skills tracked</div></div>
        <div class="stat"><div class="v">${m.window_days} days</div><div class="l">up to ${m.as_of || "–"}</div></div>
        <div class="stat"><div class="v">${m.generated_at ? m.generated_at.slice(0, 10) : "–"}</div><div class="l">last updated</div></div>
      </div>
    </div>
  </header>`;
}
