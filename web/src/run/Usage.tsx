// Hover or focus a cost or token figure to see where it comes from: per model, by kind of token, with rates.
import { useState, type ReactNode } from "react"
import "./usage.css"

export const KINDS = [["input", "Input"], ["cached", "Cached input"], ["write", "Cache write"], ["output", "Output"]] as const
type Kind = (typeof KINDS)[number][0]
export type UsageRow = Record<Kind, number> & { model: string; usd: number | null; rates: Record<Kind, number> | null }

// adds up rows of the same model; rates stay only when they all agree (the server's workbench.usage.merge)
export function addRows(have: UsageRow[], more: UsageRow[]): UsageRow[] {
  const out = new Map<string, UsageRow>()
  for (const r of [...have, ...more]) {
    const was = out.get(r.model)
    out.set(r.model, !was ? r : { ...r, input: was.input + r.input, cached: was.cached + r.cached, write: was.write + r.write,
      output: was.output + r.output, usd: was.usd === null || r.usd === null ? null : was.usd + r.usd,
      rates: JSON.stringify(was.rates) === JSON.stringify(r.rates) ? r.rates : null })
  }
  return [...out.values()]
}

export const fmtTokens = (n: number) => (n < 1000 ? String(n) : n < 1e6 ? (n / 1000).toFixed(1) + "k" : (n / 1e6).toFixed(2) + "M")
const money = (v: number | null) => (v === null ? "–" : "$" + (v === 0 ? "0" : v < 0.1 ? v.toPrecision(2) : v.toFixed(2)))
// a rate is shown exactly: $0.125, not $0.13
const rate = (v: number) => "$" + v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 6 })
const count = (n: number) => n.toLocaleString("en-US")
const total = (r: UsageRow) => r.input + r.cached + r.write + r.output
const WIDTH = 380

export function Usage({ rows = [], label, children }: { rows?: UsageRow[]; label: string; children: ReactNode }) {
  const [at, setAt] = useState<{ top?: number; bottom?: number; left: number } | null>(null)
  const show = (el: HTMLElement) => {
    const r = el.getBoundingClientRect()
    const left = Math.max(8, Math.min(r.left, window.innerWidth - WIDTH - 8))
    // open upwards in the lower half of the window, so it isn't cut off
    setAt(r.top > window.innerHeight / 2 ? { bottom: window.innerHeight - r.top, left } : { top: r.bottom, left })
  }
  return (
    <div className="utip" tabIndex={0} aria-label={label} onMouseEnter={e => show(e.currentTarget)} onMouseLeave={() => setAt(null)}
      onFocus={e => show(e.currentTarget)} onBlur={() => setAt(null)} onKeyDown={e => { if (e.key === "Escape") setAt(null) }}>
      {children}
      {at && (
        <div className={"upop" + (at.top === undefined ? " up" : "")} role="tooltip" style={{ ...at, width: WIDTH }}>
          <div className="ubox">
            {rows.length === 0 ? <p>No token breakdown recorded yet.</p> : <>
              {rows.map(r => (
                <table key={r.model}>
                  <caption><code>{r.model}</code></caption>
                  <thead><tr><th scope="col">Tokens</th><th scope="col">Count</th><th scope="col">Rate per 1M</th><th scope="col">Cost</th></tr></thead>
                  <tbody>{KINDS.map(([k, name]) => (
                    <tr key={k}><th scope="row">{name}</th><td>{count(r[k])}</td><td>{r.rates ? rate(r.rates[k]) : "–"}</td>
                      <td>{r.rates ? money((r[k] * r.rates[k]) / 1e6) : "–"}</td></tr>
                  ))}</tbody>
                  <tfoot><tr><th scope="row">Total</th><td>{count(total(r))}</td><td /><td>{money(r.usd)}</td></tr></tfoot>
                </table>
              ))}
              {rows.length > 1 && <p className="usum">All models: {count(rows.reduce((n, r) => n + total(r), 0))} tokens, {money(rows.reduce((n, r) => n + (r.usd ?? 0), 0))}</p>}
              <p>Claude Code and Copilot report the cost; Codex tokens are priced at OpenAI list rates. "–": not known.</p>
            </>}
          </div>
        </div>
      )}
    </div>
  )
}
