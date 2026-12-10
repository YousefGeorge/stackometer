// Shared Chart.js options, colored from the current theme.
import { readCssVariable } from "./ThemeColors.js";

export function defaultChartOptions() {
  const text = readCssVariable("--text-2"), grid = readCssVariable("--grid");
  return {
    responsive: true, maintainAspectRatio: false, animation: false,
    plugins: { legend: { display: false }, tooltip: { displayColors: false, padding: 10, cornerRadius: 8 } },
    scales: {
      x: { grid: { color: grid }, border: { display: false }, ticks: { color: text } },
      y: { grid: { color: grid }, border: { display: false }, ticks: { color: text } },
    },
  };
}
