import { useEffect, useState, type FormEvent, type KeyboardEvent } from "react"
import { Flap } from "../board/Flap"
import { openProject, pickFolder, type HomeJson, type Project } from "../api"
import { Mini } from "../history/mini"
import { hhmm, when } from "../history/when"
import { agentName } from "../run/reducer"
import { lineName } from "../shell/Shell"
import "../history/history.css"
import "../run/run.css"
import "./home.css"
import { homeStatus, type HomeLine } from "./status"

type Props = {
  home: HomeJson
  onOpenRun: (key: string, runId: number) => void
  onOpenProject: (key: string) => void
  onCreatePipeline: (key: string) => void
  onOpened: (p: Project) => void
}

const Chev = () => <svg className="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M6 3.5L10.5 8 6 12.5" /></svg>
const Folder = () => <svg className="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M1.8 4.2c0-.6.4-1 1-1h3.4l1.5 1.6h5.5c.6 0 1 .4 1 1v6.9c0 .6-.4 1-1 1H2.8c-.6 0-1-.4-1-1z" /></svg>

const stem = (file: string) => (file.split("/").pop() ?? file).replace(/\.ya?ml$/, "")
// Lines that need you first, then running ones, then the rest; Array.sort is stable inside each group.
const rank = (l: HomeLine) => (l.run?.ask ? 0 : l.run?.status === "running" ? 1 : 2)

// The flap word in a line's status cell, per status class; others show their first word.
const BOARD: Record<string, string> = { red: "Your turn", blue: "Running", ok: "Arrived" }

export function HomeView({ home, onOpenRun, onOpenProject, onCreatePipeline, onOpened }: Props) {
  const [path, setPath] = useState("")
  const [error, setError] = useState("")
  const [now, setNow] = useState(() => Date.now() / 1000)

  const live = home.lines.some(l => l.run?.status === "running")
  useEffect(() => {
    setNow(Date.now() / 1000)
    if (!live) return
    const t = window.setInterval(() => setNow(Date.now() / 1000), 1000)
    return () => clearInterval(t)
  }, [live, home])

  const [picking, setPicking] = useState(false)
  // A typed or pasted path opens straight away; an empty box shows the folder dialog first.
  const open = async (e: FormEvent) => {
    e.preventDefault()
    if (picking) return
    setError("")
    try {
      let target = path.trim()
      if (!target) {
        setPicking(true)
        try { target = (await pickFolder()) ?? "" } finally { setPicking(false) }
        if (!target) return
      }
      onOpened(await openProject(target)); setPath("")
    } catch (err: any) { setError(String(err.message ?? err)) }
  }
  const lines = [...home.lines].sort((a, b) => rank(a) - rank(b))
  const need = lines.filter(l => l.run?.ask).length, running = lines.filter(l => l.run?.status === "running").length
  const go = (l: HomeLine) => (l.run ? onOpenRun(l.key, l.run.id) : onOpenProject(l.key))
  const key = (l: HomeLine) => (e: KeyboardEvent) => { if (e.key === "Enter" && e.target === e.currentTarget) go(l) }
  const today = (ts: number) => when(ts, now).startsWith("Today") ? hhmm(ts) : when(ts, now)

  return (
    <div className="view home">
      <header className="head">
        <form className="hact" onSubmit={open}>
          <input className="mono" aria-label="Folder path" placeholder="Paste a path, or click Open to browse" value={path} onChange={e => setPath(e.target.value)} />
          <button className="gbtn" type="submit" disabled={picking}><Folder />{picking ? "Choosing…" : "Open"}</button>
        </form>
        <div className="title"><h2>All lines</h2></div>
        <div className="sumline">
          {need > 0 && <span className="r"><b>{need}</b> needs you</span>}
          <span><b>{running}</b> running</span>
          <span><b>{lines.length}</b> {lines.length === 1 ? "line" : "lines"} open</span>
        </div>
      </header>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="lines">
        {lines.map(l => {
          const st = homeStatus(l, now), flap = BOARD[st.cls] ?? st.words.split(" ")[0], r = l.run, pipe = l.pipelines.find(p => p.default) ?? l.pipelines[0]
          return (
            <div key={l.key} className={"lrow" + (r?.ask ? " need" : "")} data-line={lineName(l.line_index)} role="button" tabIndex={0}
              onClick={() => go(l)} onKeyDown={key(l)}>
              <div className="who"><i className="bullet">{l.name.charAt(0).toUpperCase()}</i><div><b>{l.name}</b><small>{l.path}</small></div></div>
              <div className="mid">
                <div className="t">{r ? `Run ${r.id} · ${r.title}` : "No runs yet"}</div>
                {r && r.mini.length > 0 && <Mini states={r.mini} line={lineName(l.line_index)} width={Math.min(330, r.mini.length * 30)} />}
                <div className="tags">
                  {[agentName(l.agent ?? pipe?.agent ?? "claude-code"), l.git ? "git" : "no git", pipe ? stem(pipe.file) : "no pipeline yet"]
                    .map(t => <span key={t} className="chip">{t}</span>)}
                </div>
              </div>
              <div className={"stt " + st.cls}>
                <Flap size={9} text={flap} tone={st.cls === "red" ? "blue" : st.cls === "blue" ? "amber" : st.cls === "ok" ? "green" : st.words === "Failed" ? "red" : "dim"} />
                {st.words !== flap && <b>{st.words}</b>}<small>{st.sub}</small>
                {st.createPipeline && <button className="sbtn" type="button" onClick={e => { e.stopPropagation(); onCreatePipeline(l.key) }}>Create a pipeline</button>}
              </div>
              <span className="go"><Chev /></span>
            </div>
          )
        })}
        {!lines.length && <p className="emptyi">Open a folder to add your first line.</p>}
        <section className="panel recent">
          <div className="phead"><h3>Recent across all lines</h3></div>
          <ol className="tl">
            {home.recent.slice(0, 8).map((l, i) => (
              <li key={i} className={"t-" + l.cls}>
                <time>{today(l.ts)}</time><i className="dot" />
                <div><span className="who">{l.project ? `${l.who} · ${l.project}` : l.who}</span>{l.text}</div>
              </li>
            ))}
          </ol>
        </section>
      </div>
    </div>
  )
}
