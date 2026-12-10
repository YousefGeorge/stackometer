// Filters live in the query string so a view can be shared by its URL.
import { useState, useEffect } from "preact";
import { TIME_WINDOW_OPTIONS, REQUIREMENT_OPTIONS, SORT_OPTIONS } from "../utils/CategoryLabelsAndFilterOptions.js";

const DEFAULTS = { q: "", cat: "", state: "", win: "30d", req: "all", sort: "postings", skill: "" };

function readUrl() {
  const p = new URLSearchParams(location.search);
  const s = { ...DEFAULTS };
  for (const k of Object.keys(DEFAULTS)) if (p.has(k)) s[k] = p.get(k);
  if (!TIME_WINDOW_OPTIONS[s.win]) s.win = DEFAULTS.win;
  if (!REQUIREMENT_OPTIONS[s.req]) s.req = DEFAULTS.req;
  if (!SORT_OPTIONS[s.sort]) s.sort = DEFAULTS.sort;
  return s;
}

function writeUrl(s) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(s)) if (v && v !== DEFAULTS[k]) p.set(k, v);
  const qs = p.toString();
  history.replaceState(null, "", qs ? `?${qs}` : location.pathname);
}

/** [filters, set(patch)], kept in sync with the URL. */
export function useUrlFilterState() {
  const [f, setF] = useState(readUrl);
  useEffect(() => writeUrl(f), [f]);
  return [f, (patch) => setF((old) => ({ ...old, ...patch }))];
}
