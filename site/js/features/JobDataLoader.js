// Loads data/*.json (written by `python -m stackometer.export_site`),
// falling back to data/sample/*.json when those files are missing.

async function loadJson(path) {
  const r = await fetch(path, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

export async function loadJobData() {
  const map = await loadJson("germany-states.json");
  for (const base of ["data", "data/sample"]) {
    try {
      const [meta, skills, categories, weekly, details] = await Promise.all(
        ["meta", "skills", "categories", "weekly", "details"].map((n) => loadJson(`${base}/${n}.json`)));
      const regions = await loadJson(`${base}/regions.json`).catch(() => ({ totals: {}, unknown: 0, skills: {} }));
      return { meta, skills, categories, weekly, details, regions, map };
    } catch (e) {
      console.info(`No data in ${base}/ (${e.message})`);
    }
  }
  throw new Error("No data found in data/ or data/sample/.");
}
