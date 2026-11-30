import { useEffect, useState } from "react"
import { getAudit, getProjectRuns, putSettings, resumeFrom, runAgain, type AuditLine, type Project, type RunSummary } from "../api"
import { fmtT, type RunStatus } from "../run/reducer"
import { lineName } from "../shell/Shell"
import { Mini } from "./mini"
import { dayWord, fmtBytes, hhmm, when } from "./when"
import "./history.css"

const FILTERS = [["all", "All"], ["open", "Not finished"], ["fin", "Finished"]] as const
type Filter = (typeof FILTERS)[number][0]
const finished = (r: RunSummary) => r.status === "done" || r.status === "stopped"
const OUTCOME: Record<Exclude<RunStatus, "failed">, [string, string]> = {
  done: ["ok", "Finished"], running: ["run", "Running"], waiting: ["ask", "Your turn"],
  paused: ["stop", "Paused"], queued: ["stop", "Queued"], stopped: ["stop", "Stopped"],
}
const outcome = (r: RunSummary): [string, string] =>
  r.status === "failed" ? ["fail", r.resume_from ? `Failed at ${r.resume_from.no}` : "Failed"] : OUTCOME[r.status]
const usd = (n: number) => "$" + n.toFixed(2)
const fileName = (p: string) => p.split("/").pop() ?? p

type Props = { project: Project; tick: number; onOpenRun: (runId: number) => void }

export function HistoryView({ project, tick, onOpenRun }: Props) {
  const [runs, setRuns] = useState<RunSummary[] | null>(null)
  const [bytes, setBytes] = useState(0)
  const [days, setDays] = useState(30)
  const [filter, setFilter] = useState<Filter>("all")
  const [sel, setSel] = useState<number | null>(null)
  const [audit, setAudit] = useState<AuditLine[]>([])
  const [error, setError] = useState("")
  const now = Date.now() / 1000
  const fail = (e: unknown) => setError(String((e as Error).message ?? e))

  useEffect(() => {
    let live = true
    getProjectRuns(project.key).then(r => { if (live) { setRuns(r.runs); setBytes(r.storage_bytes); setDays(r.transcript_days) } }).catch(fail)
    return () => { live = false }
  }, [project.key, tick])

  const all = runs ?? []
  const shown = all.filter(r => filter === "all" || (filter === "fin") === finished(r))
  const cur = all.find(r => r.id === sel) ?? all[0]
  const curId = cur?.id

  useEffect(() => {
    if (curId == null) { setAudit([]); return }
    let live = true
    getAudit(curId).then(a => { if (live) setAudit(a) }).catch(fail)
    return () => { live = false }
  }, [curId, tick])

  const pick = (id: number) => { setSel(id); setError("") }
  const go = (p: Promise<number>) => p.then(onOpenRun, fail)
  const total = all.reduce((a, r) => a + Math.round(r.cost_usd * 100) / 100, 0)
  const line = lineName(project.line_index)
  const dur = (r: RunSummary) => fmtT((r.ended_at ?? now) - r.started_at)

  return (
    <div className="view hist">
      <header className="head">
        <div className="crumbs">{project.name} <span>/</span> <b>History and audit</b></div>
        <div className="hact"><div className="seg">
          {FILTERS.map(([k, l]) => <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}</button>)}
        </div></div>
        <div className="title"><h2>History and audit</h2></div>
      </header>
      <div className="hbody">
        <section className="panel runs" aria-label="Runs">
          <div className="tblwrap">
            <table>
              <thead><tr><th>Run</th><th>Progress</th><th>Started</th><th className="n">Cost</th><th>Outcome</th></tr></thead>
              <tbody>
                {shown.map(r => {
                  const [cls, text] = outcome(r)
                  return (
                    <tr key={r.id} className={"r" + (cur?.id === r.id ? " sel" : "")} tabIndex={0} aria-selected={cur?.id === r.id}
                      onClick={() => pick(r.id)} onKeyDown={e => { if (e.key === "Enter") pick(r.id) }}>
                      <td><b>Run {r.id} · {r.title}</b><small className="when">{when(r.started_at, now)}</small></td>
                      <td><Mini states={r.mini} line={line} width={92} /></td>
                      <td style={{ whiteSpace: "nowrap" }}>{when(r.started_at, now)}<br /><small>{dur(r)} long</small></td>
                      <td className="n">{usd(r.cost_usd)}</td>
                      <td><span className={"oc " + cls}><i />{text}</span></td>
                    </tr>
                  )
                })}
              </tbody>
              <tfoot><tr><td colSpan={5}>
                {all.length === 0 ? (runs ? "No runs on this line yet." : "")
                  : `${all.length} runs since ${dayWord(Math.min(...all.map(r => r.started_at)), now)} · $${total.toFixed(2)} in total`}
              </td></tr></tfoot>
            </table>
          </div>
        </section>
        <section className="panel audit" aria-label="Audit log">
          {cur && <div className="ahead">
            <h3>Run {cur.id} · {cur.title}</h3>
            <small>{fileName(cur.pipeline_file)} · started {when(cur.started_at, now)} by you</small>
            {error && <p className="err" role="alert">{error}</p>}
            <div className="acts">
              {cur.status === "failed" && cur.resume_from &&
                <button type="button" className="p" onClick={() => go(resumeFrom(cur.id).then(() => cur.id))}>Resume from {cur.resume_from.no} {cur.resume_from.name}</button>}
              <button type="button" className={cur.status === "failed" ? "" : "p"} onClick={() => onOpenRun(cur.id)}>Open run</button>
              {(finished(cur) || (cur.status === "failed" && !cur.resume_from)) && <button type="button" onClick={() => go(runAgain(cur.id).then(r => r.run_id))}>Run again</button>}
            </div>
          </div>}
          <ol className="tl">
            {audit.map((l, i) => (
              <li key={i} className={"t-" + l.cls}>
                <time>{hhmm(l.ts)}</time><i className="dot" />
                <div><span className="who">{l.who}</span>{l.text}{l.note && <q>{l.note}</q>}</div>
              </li>
            ))}
          </ol>
          <div className="store">
            <span>Storage for this project: {fmtBytes(bytes)}</span>
            <span>Transcripts kept{" "}
              <select aria-label="How long to keep transcripts" value={days}
                onChange={e => { const d = Number(e.target.value); setDays(d); putSettings({ transcript_days: d }).catch(fail) }}>
                {[...new Set([7, 14, 30, 90, days])].sort((a, b) => a - b).map(d => <option key={d} value={d}>{d} days</option>)}
              </select></span>
          </div>
        </section>
      </div>
    </div>
  )
}
