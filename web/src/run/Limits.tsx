import { useEffect, useState } from "react"
import { api } from "../api"
import { agentName } from "./reducer"

export type Window = { name: string; used: number | null; resets_at: number | null; status: string; count?: number; credits?: number }
export type PlanLimits = Record<string, { at: number; status: string; windows: Window[] } | null>

const EVERY_MS = 10_000
const ORDER = ["claude-code", "codex", "github-copilot"]

// "in 2h 14m" until a window resets
export function untilReset(at: number, now: number): string {
  const m = Math.max(0, Math.round((at - now) / 60))
  if (m < 60) return `in ${m}m`
  const h = Math.floor(m / 60)
  return h < 48 ? `in ${h}h ${m % 60}m` : `in ${Math.round(h / 24)}d`
}

const clock = (t: number) => new Date(t * 1000).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })
const num = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1))

function Row({ agent, w, at, now }: { agent: string; w: Window; at: number; now: number }) {
  const reset = w.resets_at ? untilReset(w.resets_at, now) : ""
  const tip = `${agentName(agent)}, ${w.name.toLowerCase()}${w.resets_at ? `. Resets ${clock(w.resets_at)}` : ""}. Last read ${clock(at)}.`
  if (w.used === null) // Copilot: a count, no allowance on record
    return <div className="lim" title={tip}>
      <div><span>{w.name}</span><b className="num">{num(w.count ?? 0)} req</b></div>
      <small>{w.credits ? `${num(w.credits)} AI credits · ` : ""}resets {reset}</small>
    </div>
  const used = Math.min(1, w.used), full = w.status === "rejected" || used >= 1
  return <div className={"lim" + (full ? " full" : used >= 0.8 ? " warn" : "")} title={tip}>
    <div><span>{w.name}</span><b className="num">{Math.round(used * 100)}%</b></div>
    <span className="meter" role="meter" aria-label={`${agentName(agent)} ${w.name}`} aria-valuenow={Math.round(used * 100)}
      aria-valuemin={0} aria-valuemax={100}><i style={{ transform: `scaleX(${used})` }} /></span>
    {reset && <small>{full ? "Used up · " : ""}resets {reset}</small>}
  </div>
}

// The sidebar's plan limits: only the agents the pipeline in view uses, read every 10 seconds.
export function Limits({ agents }: { agents: string[] }) {
  const want = ORDER.filter(a => agents.includes(a)), key = want.join(",")
  const [got, setGot] = useState<PlanLimits>({})
  const [now, setNow] = useState(Date.now() / 1000)
  useEffect(() => {
    if (!key) return
    let gone = false
    const pull = () => api<PlanLimits>(`/api/limits?agents=${encodeURIComponent(key)}`)
      .then(l => { if (!gone) { setGot(l); setNow(Date.now() / 1000) } }).catch(() => {})
    pull()
    const t = window.setInterval(pull, EVERY_MS)
    return () => { gone = true; clearInterval(t) }
  }, [key])
  if (!want.length) return null
  return <section className="limits" aria-label="Plan limits">
    <div className="grp">Plan limits</div>
    {want.map(a => {
      const snap = got[a]
      return <div key={a} className="lim-agent">
        <h6>{agentName(a)}</h6>
        {snap ? snap.windows.map(w => <Row key={w.name} agent={a} w={w} at={snap.at} now={now} />)
          : <small className="lim-none">{a === "claude-code" ? "Shows after its first request in Workbench" : "Nothing read yet"}</small>}
      </div>
    })}
  </section>
}
