// Light, dark, or follow the system. tokens.css reads [data-theme] on <html>; no attribute means "system".
export type Theme = "system" | "light" | "dark"
export const THEME_LABEL: Record<Theme, string> = { system: "System", light: "Light", dark: "Dark" }
export const nextTheme = (t: Theme): Theme => (t === "system" ? "light" : t === "light" ? "dark" : "system")

const KEY = "workbench.theme"
export function savedTheme(): Theme {
  try { const v = localStorage.getItem(KEY); return v === "light" || v === "dark" ? v : "system" } catch { return "system" }
}
export function applyTheme(t: Theme) {
  const el = document.documentElement
  if (t === "system") delete el.dataset.theme
  else el.dataset.theme = t
}
export function setTheme(t: Theme) {
  try { if (t === "system") localStorage.removeItem(KEY); else localStorage.setItem(KEY, t) } catch { /* private mode: it just doesn't persist */ }
  applyTheme(t)
}
