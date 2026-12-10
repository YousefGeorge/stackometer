// Number formatting.

export const formatNumber = (n) => (n == null ? "–" : Number(n).toLocaleString("en"));
export const formatPercent = (n) => (n == null ? "–" : `${Number(n).toFixed(1)}%`);
