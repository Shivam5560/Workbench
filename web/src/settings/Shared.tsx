// Shared: one database per project, so teammates can review a gate or take over steps. Everything else stays local.
import { useEffect, useState, type FormEvent } from "react"
import { getShared, putShared, type SharedJson } from "../api"

const msg = (e: any) => String(e?.message ?? e)
const ago = (t?: number) => {
  if (!t) return ""
  const m = Math.round((Date.now() / 1000 - t) / 60)
  return m < 2 ? "active now" : m < 60 ? `seen ${m} min ago` : m < 1440 ? `seen ${Math.round(m / 60)} h ago` : `seen ${Math.round(m / 1440)} d ago`
}

export function Shared({ projectKey }: { projectKey: string }) {
  const [s, setS] = useState<SharedJson | null>(null)
  const [url, setUrl] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  useEffect(() => { getShared(projectKey).then(r => { setS(r); setUrl(r.url) }, e => setError(msg(e))) }, [projectKey])

  const save = (e: FormEvent, value = url) => {
    e.preventDefault()
    setBusy(true); setError("")
    putShared(projectKey, value).then(r => { setS(r); setUrl(r.url) }, err => setError(msg(err))).finally(() => setBusy(false))
  }

  return (
    <section className="scard" aria-labelledby="st-shared">
      <h3 id="st-shared">Shared with your team</h3>
      <p>Assign a gate or steps to a teammate in the pipeline editor. Their Workbench shows it under For you: they review it, or run those steps on their computer from where you left off. Only the request, the run report and step outputs go in this database. Transcripts, costs and secrets stay on each computer.</p>
      {error && <p className="err" role="alert">{error}</p>}
      {s && <div className="who">
        <span>You are <b>{s.me ? `${s.me.name} · ${s.me.email}` : "unknown"}</b></span>
        <span>Repository <b className="mono">{s.repo ?? "no remote"}</b></span>
      </div>}
      {s?.error && <p className="small" role="status">{s.error}</p>}
      <form className="addf" onSubmit={save}>
        <input className="mono" aria-label="Database URL" value={url} placeholder="postgresql://user:password@host:5432/db"
          onChange={e => setUrl(e.target.value)} />
        <button className="gbtn p" type="submit" disabled={busy || url === (s?.url ?? "")}>{busy ? "Connecting…" : "Save and connect"}</button>
        {s?.set && <button className="gbtn" type="button" disabled={busy} onClick={e => save(e, "")}>Stop sharing</button>}
      </form>
      {s?.set && <div className="links" style={{ marginTop: 12 }}>
        {s.members.map(m => (
          <div key={m.email} className="link member">
            <span className="ic" aria-hidden="true">{(m.name ?? m.email).charAt(0).toUpperCase()}</span>
            <div><b>{m.name ?? m.email}</b><small className="mono">{m.email}</small></div>
            <small>{s.me?.email === m.email ? "you" : ago(m.seen_at)}</small>
          </div>
        ))}
        {!s.members.length && <p className="small">No one yet. Teammates appear when they connect to the same database.</p>}
      </div>}
      <p className="small" style={{ marginTop: 12 }}>Any Postgres works: Supabase, Neon, or your company's. Each teammate pastes the same URL; it is saved on their computer only. Teammates are matched by the git remote, and each person by <code>git config user.email</code>. Hand-offs push the run's branch to the remote, so run them on a branch. <code>sqlite:///path</code> also works, to try it alone.</p>
    </section>
  )
}
