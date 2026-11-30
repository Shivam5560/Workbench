import { useEffect, useState } from "react"
import { getDiff } from "../api"
import { Diff, Ico } from "./Feed"

// One changed file: click to read its diff here instead of opening the editor.
export function FileDiff({ runId, path, counts, tick }: { runId: number; path: string; counts: [number, number]; tick: number }) {
  const [open, setOpen] = useState(false)
  const [diff, setDiff] = useState<string | null>(null)
  const [err, setErr] = useState("")
  useEffect(() => {
    if (!open) return
    let live = true
    getDiff(runId, path).then(r => { if (live) { setDiff(r.diff); setErr("") } }).catch(e => { if (live) setErr(String(e.message ?? e)) })
    return () => { live = false }
  }, [open, runId, path, tick])
  const lines = (diff ?? "").split("\n").filter(l => !/^(diff --git|index |--- |\+\+\+ |new file mode|deleted file mode)/.test(l))
  return (
    <li className={"fd" + (open ? " on" : "")}>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Ico n="read" /><code>{path}</code><Diff d={counts} /><span className="fd-car" aria-hidden="true">{open ? "▾" : "▸"}</span>
      </button>
      {open && (err ? <p className="fd-msg">{err}</p>
        : diff === null ? <p className="fd-msg">Loading…</p>
        : !diff ? <p className="fd-msg">No difference from the starting point. The change may have been undone.</p>
        : <pre className="fd-body">{lines.map((l, i) => (
            <span key={i} className={l.startsWith("@@") ? "h" : l.startsWith("+") ? "a" : l.startsWith("-") ? "d" : ""}>{l || " "}{"\n"}</span>
          ))}</pre>)}
    </li>
  )
}
