import { memo, useEffect, useLayoutEffect, useRef, useState } from "react"
import { getTranscript, type TranscriptRec } from "../api"
import { Markdown } from "./Markdown"
import { subagentText } from "./reducer"

const str = (v: unknown) => (typeof v === "string" ? v : "")
const FIRST = ["command", "file_path", "path", "pattern", "url", "query", "description"]

// "Bash(npm test)": the name plus the one argument that says what the call did.
export function toolHead(t: TranscriptRec): string {
  const name = t.name || t.verb || "Tool", i = t.input ?? {}
  const arg = FIRST.map(k => str(i[k])).find(Boolean) ?? Object.values(i).map(str).find(Boolean) ?? t.target ?? ""
  return `${name}(${arg.split("\n")[0].slice(0, 120)})`
}


function Fold({ label, children }: { label: string; children: React.ReactNode }) {
  const [on, setOn] = useState(false)
  return <div className="tx-fold"><button type="button" aria-expanded={on} onClick={() => setOn(!on)}>{on ? "▾" : "▸"} {label}</button>{on && children}</div>
}

function Result({ r }: { r: TranscriptRec }) {
  const [more, setMore] = useState(false)
  const lines = (r.text ?? "").split("\n"), long = lines.length > 5
  return (
    <div className={"tx-res" + (r.is_error ? " err" : "")}>
      <span aria-hidden="true">⎿</span>
      <div><pre>{(more ? lines : lines.slice(0, 5)).join("\n") || "(no output)"}</pre>
        {long && <button type="button" onClick={() => setMore(!more)}>{more ? "Show less" : `Show more (${lines.length - 5} lines)`}</button>}</div>
    </div>
  )
}

const Tool = memo(function Tool({ t, r }: { t: TranscriptRec; r?: TranscriptRec }) {
  const i = t.input ?? {}
  const edit = typeof i.old_string === "string" && typeof i.new_string === "string"
  return (
    <div className="tx-tool">
      <div className="tx-head"><span aria-hidden="true">●</span> <code>{toolHead(t)}</code></div>
      {Object.keys(i).length > 0 && <Fold label="Input">
        {edit ? <pre className="tx-diff"><del>{"− " + String(i.old_string).split("\n").join("\n− ")}</del><ins>{"+ " + String(i.new_string).split("\n").join("\n+ ")}</ins></pre>
          : <pre className="tx-code">{JSON.stringify(i, null, 2)}</pre>}
      </Fold>}
      {r && <Result r={r} />}
    </div>
  )
})

// A check's command and what it printed. The end of a build log is what matters, so that shows first.
const TAIL = 14
const Check = memo(function Check({ t }: { t: TranscriptRec }) {
  const [all, setAll] = useState(false)
  const lines = (t.output ?? "").replace(/\n+$/, "").split("\n"), hidden = lines.length - TAIL, failed = t.exit !== 0
  return (
    <div className="tx-tool tx-check">
      <div className="tx-head"><span aria-hidden="true">●</span> <code>{t.run}</code></div>
      <div className={"tx-exit" + (failed ? " err" : "")}>{failed ? "Failed" : "Passed"} · exit {t.exit} · {t.machine ? `on ${t.machine}` : "on this computer"}</div>
      <div className={"tx-res" + (failed ? " err" : "")}>
        <span aria-hidden="true">⎿</span>
        <div>{hidden > 0 && <button type="button" onClick={() => setAll(!all)}>{all ? "Show less" : `Show ${hidden} earlier lines`}</button>}
          <pre>{(all ? lines : lines.slice(-TAIL)).join("\n") || "(no output)"}</pre></div>
      </div>
    </div>
  )
})

// One message or thought. Records never change once written, so each is drawn once.
const Entry = memo(function Entry({ r }: { r: TranscriptRec }) {
  if (r.kind === "prompt") {
    const long = (r.text ?? "").length > 600
    return <div className="tx-you"><small>{r.steer ? "You → agent" : "You"}</small>{long ? <Fold label="Prompt sent to the agent"><Markdown text={r.text ?? ""} /></Fold> : <Markdown text={r.text ?? ""} />}</div>
  }
  if (r.kind === "text") return <div className="tx-msg"><Markdown text={r.text ?? ""} /></div>
  return <Fold label="Thinking"><div className="tx-think">{r.text}</div></Fold>
})

const EVERY_MS = 350 // the closest two requests for one step may start

// The step's records, fetched incrementally: one request at a time, asking only for what is new, however fast
// events arrive.
function useRecords(runId: number, step: string, tick: number): TranscriptRec[] | null {
  const key = `${runId}/${step}`
  const [got, setGot] = useState<{ key: string; recs: TranscriptRec[] } | null>(null)
  const job = useRef({ key: "", recs: [] as TranscriptRec[], busy: false, again: false, timer: 0, at: 0 })
  useEffect(() => {
    let j = job.current
    if (j.key !== key) {
      clearTimeout(j.timer)
      j = job.current = { key, recs: [], busy: false, again: false, timer: 0, at: 0 }
    }
    const pull = () => {
      if (j.busy) { j.again = true; return }
      if (j.timer) return // one is already due
      const wait = j.at + EVERY_MS - Date.now()
      if (wait > 0) { j.timer = window.setTimeout(() => { j.timer = 0; if (job.current === j) pull() }, wait); return }
      j.busy = true
      j.at = Date.now()
      getTranscript(runId, step, j.recs.length).then(more => {
        if (job.current !== j) return
        j.recs = more.length ? [...j.recs, ...more] : j.recs
        setGot({ key, recs: j.recs })
      }).catch(() => { if (job.current === j) setGot({ key, recs: j.recs }) }).finally(() => {
        j.busy = false
        if (j.again && job.current === j) { j.again = false; pull() }
      })
    }
    pull()
  }, [key, tick]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { clearTimeout(job.current.timer); job.current = { ...job.current, key: "" } }, [])
  return got?.key === key ? got.recs : null
}

export type Sub = { id: string; task: string; name: string; done: boolean; model?: string }
// "claude-opus-5-5-20261001" -> "opus-5-5"
export const shortModel = (m?: string) => m?.replace(/^claude-/, "").replace(/-\d{8}$/, "")

// The subagents a step started, from their own records: the Agent call's id names whose records are whose,
// and the first reply says which model each runs on.
export function subagents(recs: TranscriptRec[]): Sub[] {
  const by = new Map<string, Sub>(), task = new Map<string, string>()
  for (const r of recs) {
    if (r.agent && r.model) { const s = by.get(r.agent); if (s && !s.model) s.model = r.model }
    if (r.kind !== "subagent" || !r.id) continue
    if (r.status === "started" && r.tool_use_id) {
      task.set(r.id, r.tool_use_id)
      by.set(r.tool_use_id, { id: r.tool_use_id, task: r.id, name: r.name || "Subagent", done: false })
    } else {
      const s = by.get(task.get(r.id) ?? "")
      if (s) s.done = true
    }
  }
  return [...by.values()]
}

type Props = {
  runId: number; step: string; tick: number; running?: boolean
  onTarget?: (s: Sub | null) => void // the running subagent you are looking at, if any: where messages go
  onStop?: (task: string) => void
}

export function Transcript({ runId, step, tick, running, onTarget, onStop }: Props) {
  const recs = useRecords(runId, step, tick)
  const [view, setView] = useState("main") // "main", "all" or a subagent's Agent call id
  useEffect(() => setView("main"), [step])
  const subs = recs ? subagents(recs) : [], picked = subs.find(s => s.id === view)
  const target = running && picked && !picked.done ? picked : null
  useEffect(() => { onTarget?.(target) }, [target?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  const end = useRef<HTMLDivElement>(null)
  const atEnd = useRef(true)
  // follow the newest record, unless you have scrolled up to read. Where you are is noted on scroll, before
  // new records land: measured after, one long record would look like you had scrolled away.
  const box = () => end.current?.closest(".dbody") as HTMLElement | null | undefined
  useEffect(() => {
    const b = box()
    if (!b) return
    const on = () => { atEnd.current = b.scrollHeight - b.scrollTop - b.clientHeight < 80 }
    b.addEventListener("scroll", on, { passive: true })
    return () => b.removeEventListener("scroll", on)
  }, [recs === null]) // eslint-disable-line react-hooks/exhaustive-deps
  useLayoutEffect(() => {
    const b = box()
    if (b && atEnd.current) b.scrollTop = b.scrollHeight
  }, [recs])
  if (!recs) return <p className="tx-empty">Loading…</p>
  if (!recs.length) return <p className="tx-empty">{running ? "Running. The output shows when the command ends." : "This step hasn't started yet."}</p>
  const results = new Map(recs.filter(r => r.kind === "tool_result").map(r => [r.tool_use_id, r]))
  const names = new Map(subs.map(s => [s.id, s.name]))
  const mainModel = shortModel(recs.find(r => !r.agent && r.model)?.model)
  const shown = view === "all" ? recs : recs.filter(r => (r.agent ?? "main") === view)
  const draw = (r: TranscriptRec, n: number) => {
    if (r.kind === "prompt" || r.kind === "text" || r.kind === "thinking") return <Entry key={n} r={r} />
    if (r.kind === "tool") return <Tool key={n} t={r} r={results.get(r.id)} />
    if (r.kind === "check") return <Check key={n} t={r} />
    if (r.kind === "subagent") return <div key={n} className="tx-msg tx-sub">{subagentText(r)}</div>
    return null
  }
  return (
    <div className="txlog">
      {subs.length > 0 && <div className="tx-tabs" role="group" aria-label="Whose transcript">
        <button type="button" aria-pressed={view === "main"} onClick={() => setView("main")}>
          Main agent{mainModel && <em>{mainModel}</em>}</button>
        {subs.map(s => <button key={s.id} type="button" aria-pressed={view === s.id} onClick={() => setView(s.id)} title={s.name}>
          <i className={s.done ? "done" : "live"} aria-label={s.done ? "finished" : "running"} />{s.name}
          {s.model && <em>{shortModel(s.model)}</em>}</button>)}
        <button type="button" aria-pressed={view === "all"} onClick={() => setView("all")}>All</button>
      </div>}
      {target && onStop && <div className="tx-subbar">
        <span>{target.name} is running. Messages below go to it through the main agent.</span>
        <button type="button" className="gbtn" onClick={() => onStop(target.task)}>Stop subagent</button>
      </div>}
      {shown.map((r, n) => view === "all" && r.agent
        ? <div key={n} className="tx-nested"><small>{names.get(r.agent) ?? "Subagent"}</small>{draw(r, n)}</div>
        : draw(r, n))}
      <div ref={end} />
    </div>
  )
}
