// Light/dark theme toggle that remembers the choice and follows the OS otherwise.
import { useState, useEffect } from "preact";

/** {dark, toggle, key}: key changes whenever the colors do, so charts can redraw on it. */
export function useThemePreference() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || "");
  useEffect(() => {
    const mq = matchMedia("(prefers-color-scheme: dark)");
    // Following the OS theme: bump the key so the charts redraw with the new colors.
    const h = () => setTheme((t) => (t === "light" || t === "dark" ? t : `auto-${Date.now()}`));
    mq.addEventListener("change", h);
    return () => mq.removeEventListener("change", h);
  }, []);
  const dark = theme === "dark" || (!["light", "dark"].includes(theme) && matchMedia("(prefers-color-scheme: dark)").matches);
  const toggle = () => {
    const next = dark ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("theme", next); } catch (e) {}
    setTheme(next);
  };
  return { dark, toggle, key: theme + dark };
}
