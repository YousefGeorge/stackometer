// Page footer about the data source.
import { html } from "preact";
import { formatNumber } from "../utils/NumberFormatting.js";

export function PageFooter({ meta: m }) {
  const updated = m.generated_at ? new Date(m.generated_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : "–";
  return html`<footer class="wrap">
    <p><b>About the data.</b> Job postings for IT jobs in Germany from the job search of the
      ${" "}<a href="https://www.arbeitsagentur.de/jobsuche/" target="_blank" rel="noopener">Bundesagentur für Arbeit</a>,
      fetched daily. A language model extracts the skills of each posting; a posting counts on the day it was published
      and in the state of its first work location. Shares are the percentage of postings in the window that ask for the skill.</p>
    <p>${formatNumber(m.total_postings)} postings from ${m.as_of ? `the ${m.window_days} days up to ${m.as_of}` : "–"} · updated ${updated} ·
      ${" "}Map: <a href="https://github.com/isellsoap/deutschlandGeoJSON" target="_blank" rel="noopener">deutschlandGeoJSON</a> ·
      ${" "}<a href="https://github.com/YousefGeorge/stackometer" target="_blank" rel="noopener">Source on GitHub</a></p>
  </footer>`;
}
