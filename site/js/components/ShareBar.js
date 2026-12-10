import { html } from "preact";

/** Horizontal bar, width in percent (0–100). */
export const ShareBar = ({ width, title }) =>
  html`<div class="bar" title=${title}><span style=${{ width: `${width}%` }}></span></div>`;
