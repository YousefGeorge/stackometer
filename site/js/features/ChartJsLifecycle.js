// Creates a Chart.js chart on a canvas and redraws it when deps change.
// Chart.js is loaded as a global by index.html.
import { useEffect, useRef } from "preact";

export function useChartJs(makeConfig, deps) {
  const canvas = useRef(null);
  useEffect(() => {
    if (!canvas.current || !window.Chart) return;
    const chart = new window.Chart(canvas.current, makeConfig());
    return () => chart.destroy();
  }, deps);
  return canvas;
}
