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
    return <div className="tx-you"><small>You</small>{long ? <Fold label="Prompt sent to the agent"><Markdown text={r.text ?? ""} /></Fold> : <Markdown text={r.text ?? ""} />}</div>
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

export function Transcript({ runId, step, tick, running }: { runId: number; step: string; tick: number; running?: boolean }) {
  const recs = useRecords(runId, step, tick)
  const end = useRef<HTMLDivElement>(null)
  const seen = useRef(0)
  // follow the newest record, unless you have scrolled up to read
  useLayoutEffect(() => {
    const box = end.current?.closest(".dbody"), first = seen.current === 0
    seen.current = recs?.length ?? 0
    if (box && (first || box.scrollHeight - box.scrollTop - box.clientHeight < 240)) box.scrollTop = box.scrollHeight
  }, [recs])
  if (!recs) return <p className="tx-empty">Loading…</p>
  if (!recs.length) return <p className="tx-empty">{running ? "Running. The output shows when the command ends." : "This step hasn't started yet."}</p>
  const results = new Map(recs.filter(r => r.kind === "tool_result").map(r => [r.tool_use_id, r]))
  return (
    <div className="txlog">
      {recs.map((r, n) => {
        if (r.kind === "prompt" || r.kind === "text" || r.kind === "thinking") return <Entry key={n} r={r} />
        if (r.kind === "tool") return <Tool key={n} t={r} r={results.get(r.id)} />
        if (r.kind === "check") return <Check key={n} t={r} />
        if (r.kind === "subagent") return <div key={n} className="tx-msg tx-sub">{subagentText(r)}</div>
        return null
      })}
      <div ref={end} />
    </div>
  )
}
