// Dark or light, nothing else; dark is the default. tokens.css reads [data-theme] on <html>.
export type Theme = "dark" | "light"
export const THEMES: Theme[] = ["dark", "light"]
export const THEME_LABEL: Record<Theme, string> = { dark: "Dark", light: "Light" }

const KEY = "workbench.theme"
export function savedTheme(): Theme {
  try { return localStorage.getItem(KEY) === "light" ? "light" : "dark" } catch { return "dark" }
}
export function applyTheme(t: Theme) {
  document.documentElement.dataset.theme = t
}
export function setTheme(t: Theme) {
  try { localStorage.setItem(KEY, t) } catch { /* private mode: it just doesn't persist */ }
  applyTheme(t)
}
