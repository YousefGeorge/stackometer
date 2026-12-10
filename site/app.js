// Stackometer website: Preact + htm from a CDN, no build step; index.html maps "preact" to it.
// js/components: one UI component per file; js/features: data, state and hooks; js/utils: pure helpers.
import { html, render, useMemo } from "preact";
import { TIME_WINDOW_OPTIONS, categoryLabel } from "./js/utils/CategoryLabelsAndFilterOptions.js";
import { formatNumber } from "./js/utils/NumberFormatting.js";
import { toggleSelection } from "./js/utils/ToggleSelection.js";
import { loadJobData } from "./js/features/JobDataLoader.js";
import { useUrlFilterState } from "./js/features/UrlFilterState.js";
import { buildSkillRows, rankAndFilterSkillRows } from "./js/features/SkillTableRows.js";
import { useThemePreference } from "./js/features/ThemePreference.js";
import { PageHeader } from "./js/components/PageHeader.js";
import { FilterControls } from "./js/components/FilterControls.js";
import { CategoryFilterChips } from "./js/components/CategoryFilterChips.js";
import { HighlightCards } from "./js/components/HighlightCards.js";
import { SkillDetailPanel } from "./js/components/SkillDetailPanel.js";
import { GermanyStateMap } from "./js/components/GermanyStateMap.js";
import { TopSkillsBarChart } from "./js/components/TopSkillsBarChart.js";
import { AllSkillsTable } from "./js/components/AllSkillsTable.js";
import { CategoryShareCards } from "./js/components/CategoryShareCards.js";
import { PageFooter } from "./js/components/PageFooter.js";

const REQ_PHRASE = { all: "", required: "postings that require it, of all ", nice: "postings that list it as nice to have, of all " };
const REQ_UNIT = { all: "postings", required: "require it", nice: "list it as nice to have" };

function App({ data }) {
  const [f, set] = useUrlFilterState();
  const theme = useThemePreference();
  const m = data.meta;

  // A state forces the 30-day window; weekly windows have no required/nice split.
  const state = data.map.states.some((s) => s.name === f.state) ? f.state : "";
  const stateEmpty = state && !data.regions.totals[state];
  const win = state ? "30d" : f.win;
  const weeklyWin = win !== "30d";
  const req = weeklyWin ? "all" : f.req;

  const all = useMemo(() => buildSkillRows(data, win, req, state), [data, win, req, state]);
  const rows = useMemo(() => rankAndFilterSkillRows(all, f), [all, f.q, f.cat, f.sort]);
  const chartRows = useMemo(() => [...rows].sort((a, b) => b.count - a.count), [rows]);
  const catCounts = useMemo(() => {
    const counts = {};
    for (const r of all) counts[r.category] = (counts[r.category] || 0) + 1;
    return counts;
  }, [all]);

  const pick = (skill) => set({ skill: toggleSelection(f.skill, skill) });
  const where = state || "Germany";
  const headline = f.cat ? `Top ${categoryLabel(f.cat).toLowerCase()} in ${where}` : `Top IT skills in ${where}`;
  const postingsHere = state ? data.regions.totals[state] : m.total_postings;
  // All categories always, so the chip row keeps its size when a filter empties some.
  const cats = data.categories.map((c) => c.category);
  const showAll = html`<button class="link" onClick=${() => set({ state: "" })}>Show all of Germany</button>`;

  return html`
  <${PageHeader} meta=${m} theme=${theme} />
  <main class="wrap">
    <${FilterControls} f=${f} set=${set} win=${win} req=${req} state=${state} weeklyWin=${weeklyWin} />
    <${CategoryFilterChips} cats=${cats} counts=${catCounts} total=${all.length}
      active=${f.cat} onPick=${(c) => set({ cat: c })} />
    <${HighlightCards} rows=${chartRows} data=${data} state=${state} onPick=${pick} />
    ${f.skill && html`<${SkillDetailPanel} data=${data} skill=${f.skill} rows=${all} theme=${theme.key}
      onPick=${(s) => set({ skill: s })} onClose=${() => set({ skill: "" })} />`}
    <div class="split">
      <section class="card map-card">
        <h2>${f.skill ? `Where ${f.skill} is asked for` : "Where the jobs are"}</h2>
        <${GermanyStateMap} data=${data} state=${state} skill=${f.skill} theme=${theme.key} onPick=${(s) => set({ state: s })} />
      </section>
      <section class="card">
        <h2>${headline}</h2>
        <p class="sub">Share of ${REQ_PHRASE[req]}${formatNumber(postingsHere)} postings${state ? ` in ${state}` : ""}, ${TIME_WINDOW_OPTIONS[win].toLowerCase()}. Click a bar for details.</p>
        ${stateEmpty ? html`<p class="notice"><b>No postings with state data for ${state} yet.</b>
          ${" "}${Object.keys(data.regions.totals).length ? "None of the postings in the window are located there."
            : "States are recorded from the next daily run on, so the numbers per state start filling up then."}
          ${" "}${showAll}</p>`
          : html`<${TopSkillsBarChart} rows=${chartRows} onPick=${pick} selected=${f.skill} theme=${theme.key} unit=${REQ_UNIT[req]} />`}
      </section>
    </div>
    <${AllSkillsTable} rows=${rows} selected=${f.skill} onPick=${pick}
      resetKey=${[f.q, f.cat, f.state, f.win, f.req, f.sort].join("|")}
      footnote=${`Trend: change of the share in percentage points (pp) against the ${weeklyWin ? "same number of weeks before" : `previous ${m.window_days} days`}${state ? " (not available per state)" : ""}.`} />
    <${CategoryShareCards} data=${data} active=${f.cat} onPick=${(c) => set({ cat: c, skill: "" })} />
  </main>
  <${PageFooter} meta=${m} />`;
}

loadJobData()
  .then((data) => { const root = document.getElementById("app"); root.textContent = ""; render(html`<${App} data=${data} />`, root); })
  .catch((e) => {
    document.getElementById("app").innerHTML = `<p class="loading">Could not load the data: ${e.message}</p>`;
  });
