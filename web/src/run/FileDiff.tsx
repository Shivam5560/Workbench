import { useEffect, useState } from "react"
import { getDiff } from "../api"
import { Diff, Ico } from "./Feed"

// A changed file in the right column; opening it shows its diff in the wide middle column.
export function FileRow({ path, counts, open, onOpen }: { path: string; counts: [number, number] | null; open: boolean; onOpen: () => void }) {
  return (
    <li className={"fd" + (open ? " on" : "")}>
      <button type="button" aria-pressed={open} onClick={onOpen} title={open ? "Showing this diff" : "Show this file's diff"}>
        <Ico n="read" /><code>{path.split("/").flatMap((p, i) => i ? ["/", <wbr key={i} />, p] : [p])}</code>{counts && <Diff d={counts} />}
      </button>
    </li>
  )
}

// The diff of one file, read from the run's folder (git headers dropped, lines colored).
export function DiffView({ runId, path, tick }: { runId: number; path: string; tick: number }) {
  const [diff, setDiff] = useState<string | null>(null)
  const [err, setErr] = useState("")
  useEffect(() => {
    let live = true
    setDiff(null); setErr("")
    getDiff(runId, path).then(r => { if (live) setDiff(r.diff) }).catch(e => { if (live) setErr(String(e.message ?? e)) })
    return () => { live = false }
  }, [runId, path, tick])
  if (err) return <p className="fd-msg">{err}</p>
  if (diff === null) return <p className="fd-msg">Loading…</p>
  if (!diff) return <p className="fd-msg">No difference from the starting point. The change may have been undone.</p>
  const lines = diff.split("\n").filter(l => !/^(diff --git|index |--- |\+\+\+ |new file mode|deleted file mode|\\ No newline)/.test(l))
  return (
    <pre className="fd-body">{lines.map((l, i) => (
      <span key={i} className={l.startsWith("@@") ? "h" : l.startsWith("+") ? "a" : l.startsWith("-") ? "d" : ""}>{l || " "}{"\n"}</span>
    ))}</pre>
  )
}
