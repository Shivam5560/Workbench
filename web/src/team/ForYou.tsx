// For you: what teammates asked of you through the shared database. A review to answer, or steps to take over.
import { useState } from "react"
import { acceptHandoff, declineHandoff, decideReview, type TeamRequest } from "../api"
import { Markdown } from "../run/Markdown"
import { PersonMark } from "../shell/Shell"
import "./team.css"

const msg = (e: any) => String(e?.message ?? e)
const ago = (t: number) => {
  const m = Math.round((Date.now() / 1000 - t) / 60)
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`
}

function Card({ r, onDone, onOpenRun }: { r: TeamRequest; onDone: () => void; onOpenRun: (key: string, runId: number) => void }) {
  const [note, setNote] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const act = <T,>(p: Promise<T>, then: (x: T) => void = onDone) => {
    setBusy(true); setError("")
    p.then(then, e => { setError(msg(e)); setBusy(false) })
  }
  const review = r.kind === "review"
  const running = r.status === "accepted" && r.reply.run
  const prog = r.reply.progress
  return (
    <article className="req" aria-labelledby={`req-${r.id}`}>
      <header>
        <span className={"kind " + r.kind}>{review ? "Review" : "Hand-off"}</span>
        <h3 id={`req-${r.id}`}>{r.title}</h3>
        <small>{r.project_name} · from <b>{r.from_name}</b> · {ago(r.created_at)}</small>
      </header>
      <dl>
        <div><dt>{review ? "Gate" : r.steps.length > 1 ? "Steps" : "Step"}</dt><dd>{r.steps.join(", ")}</dd></div>
        {r.branch && <div><dt>Branch</dt><dd className="mono">{r.branch}</dd></div>}
        {r.run != null && <div><dt>Their run</dt><dd>Run {r.run}</dd></div>}
      </dl>
      {r.note && <blockquote>{r.note}</blockquote>}
      {r.report && <details>
        <summary>Run report so far</summary>
        <div className="md"><Markdown text={r.report} /></div>
      </details>}
      {error && <p className="err" role="alert">{error}</p>}
      {running ? (
        <div className="acts">
          <span className="small">Running here as run {r.reply.run}{prog ? ` · ${prog.done} of ${prog.total} done` : ""}. {r.from_name}'s run carries on when it finishes.</span>
          <button type="button" className="gbtn p" onClick={() => onOpenRun(r.project, r.reply.run!)}>Open run {r.reply.run}</button>
        </div>
      ) : <>
        <label className="note">{review ? "Note (sent back with your answer)" : "Note (if you decline)"}
          <textarea value={note} onChange={e => setNote(e.target.value)} placeholder={review ? "What to change, or why it's good" : "Why you can't take it"} /></label>
        <div className="acts">
          {review ? <>
            <button type="button" className="gbtn p" disabled={busy} onClick={() => act(decideReview(r.id, r.project, "approve", note))}>Approve</button>
            {r.can_send_back && <button type="button" className="gbtn" disabled={busy || !note.trim()} title={note.trim() ? undefined : "Say what to change"}
              onClick={() => act(decideReview(r.id, r.project, "send_back", note))}>Send back</button>}
            <span className="small">Check the branch in your own editor; the report shows the checks and changes.</span>
          </> : <>
            <button type="button" className="gbtn p" disabled={busy}
              onClick={() => act(acceptHandoff(r.id, r.project), x => onOpenRun(r.project, x.run_id))}>{busy ? "Starting…" : "Accept and start"}</button>
            <button type="button" className="gbtn" disabled={busy} onClick={() => act(declineHandoff(r.id, r.project, note))}>Decline</button>
            <span className="small">Starts the steps on this computer, on <span className="mono">{r.branch}</span>, from {r.from_name}'s outputs.</span>
          </>}
        </div>
      </>}
    </article>
  )
}

type Props = { requests: TeamRequest[] | null; error: string; onChange: () => void; onOpenRun: (key: string, runId: number) => void }

export function ForYou({ requests, error, onChange, onOpenRun }: Props) {
  return (
    <div className="view foryou">
      <header className="head">
        <div className="crumbs">Workbench <span>/</span> <b>For you</b></div>
        <div className="title"><h2>For you</h2></div>
      </header>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="reqs">
        {requests?.map(r => <Card key={r.id} r={r} onDone={onChange} onOpenRun={onOpenRun} />)}
        {requests && !requests.length && (
          <div className="empty">
            <PersonMark size={22} />
            <p><b>Nothing for you right now.</b></p>
            <p className="small">When a teammate assigns you a review or hands you steps, it shows here. Shared needs a database in each project's settings.</p>
          </div>
        )}
      </div>
    </div>
  )
}
