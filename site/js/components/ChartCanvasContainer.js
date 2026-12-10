import { html } from "preact";

/** Fixed-height box holding a chart canvas. */
export const ChartCanvasContainer = ({ canvas, height, label }) => html`<div class="chart-box" style=${{ height }}>
  <canvas ref=${canvas} role="img" aria-label=${label}></canvas></div>`;
