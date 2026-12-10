// Colors read from the CSS variables in style.css.

export const readCssVariable = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const hexToRgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));

/** Sequential scale through three stops: --seq-0 (low), --seq-mid, --seq-1 (high). */
export function sequentialMapColor(t) {
  t = Math.max(0, Math.min(1, t));
  const [from, to, u] = t < 0.5 ? ["--seq-0", "--seq-mid", t * 2] : ["--seq-mid", "--seq-1", t * 2 - 1];
  const a = hexToRgb(readCssVariable(from)), b = hexToRgb(readCssVariable(to));
  return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * u)).join(",")})`;
}
