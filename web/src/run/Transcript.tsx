import { useEffect, useState } from "react"
import { getTranscript, type TranscriptRec } from "../api"

const str = (v: unknown) => (typeof v === "string" ? v : "")
const FIRST = ["command", "file_path", "path", "pattern", "url", "query", "description"]

// "Bash(npm test)": the name plus the one argument that says what the call did.
export function toolHead(t: TranscriptRec): string {
  const name = t.name || t.verb || "Tool", i = t.input ?? {}
  const arg = FIRST.map(k => str(i[k])).find(Boolean) ?? Object.values(i).map(str).find(Boolean) ?? t.target ?? ""
  return `${name}(${arg.split("\n")[0].slice(0, 120)})`
}

// Plain text with `code` spans and ``` fences as mono; no markdown library.
function Rich({ text }: { text: string }) {
  return <>{text.split(/(```[\s\S]*?```)/g).map((p, n) => p.startsWith("```")
    ? <pre key={n} className="tx-code">{p.replace(/^```[^\n]*\n?/, "").replace(/\n?```$/, "")}</pre>
    : <span key={n}>{p.split(/(`[^`\n]+`)/g).map((q, k) => q.length > 2 && q.startsWith("`") && q.endsWith("`") ? <code key={k}>{q.slice(1, -1)}</code> : q)}</span>)}</>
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

function Tool({ t, r }: { t: TranscriptRec; r?: TranscriptRec }) {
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
}

export function Transcript({ runId, step, tick }: { runId: number; step: string; tick: number }) {
  const [recs, setRecs] = useState<TranscriptRec[] | null>(null)
  useEffect(() => {
    let live = true
    getTranscript(runId, step).then(r => { if (live) setRecs(r) }).catch(() => { if (live) setRecs(x => x ?? []) })
    return () => { live = false }
  }, [runId, step, tick])
  if (!recs) return <p className="tx-empty">Loading…</p>
  if (!recs.length) return <p className="tx-empty">This step hasn't started yet.</p>
  const results = new Map(recs.filter(r => r.kind === "tool_result").map(r => [r.tool_use_id, r]))
  return (
    <div className="txlog">
      {recs.map((r, n) => {
        if (r.kind === "prompt") {
          const long = (r.text ?? "").length > 600
          return <div key={n} className="tx-you"><small>You</small>{long ? <Fold label="Prompt sent to the agent"><Rich text={r.text ?? ""} /></Fold> : <Rich text={r.text ?? ""} />}</div>
        }
        if (r.kind === "text") return <div key={n} className="tx-msg"><Rich text={r.text ?? ""} /></div>
        if (r.kind === "thinking") return <Fold key={n} label="Thinking"><div className="tx-think">{r.text}</div></Fold>
        if (r.kind === "tool") return <Tool key={n} t={r} r={results.get(r.id)} />
        return null
      })}
    </div>
  )
}
