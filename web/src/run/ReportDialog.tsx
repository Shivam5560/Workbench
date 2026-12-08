// The run report: the project's report.md (or the built-in one) filled in, to copy into a ticket or pull request.
import { useEffect, useRef, useState } from "react"
import { getReport } from "../api"
import { Markdown } from "./Markdown"

export function ReportDialog({ runId, onClose }: { runId: number; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const [md, setMd] = useState<string | null>(null)
  const [template, setTemplate] = useState<string | null>(null)
  const [view, setView] = useState<"preview" | "markdown">("preview")
  const [note, setNote] = useState("")
  const [error, setError] = useState("")

  useEffect(() => {
    const d = ref.current
    if (d && !d.open) d.showModal?.()
    getReport(runId).then(r => { setMd(r.markdown); setTemplate(r.template) }, e => setError(String(e?.message ?? e)))
  }, [runId])

  const copy = () => {
    if (md === null) return
    navigator.clipboard?.writeText(md).then(() => setNote("Copied. Paste it into the ticket or pull request."), () => setNote("Couldn't copy. Select the text and copy it."))
  }
  const download = () => {
    if (md === null) return
    const a = document.createElement("a")
    a.href = URL.createObjectURL(new Blob([md], { type: "text/markdown" }))
    a.download = `run-${runId}-report.md`
    a.click()
    URL.revokeObjectURL(a.href)
  }

  return (
    <dialog ref={ref} className="report" aria-labelledby="rep-title" onClose={onClose} onCancel={onClose}>
      <header>
        <div><h3 id="rep-title">Run {runId} report</h3>
          <small>{template ? <>From <code>{template}</code></> : <>Built-in layout. Add <code>report.md</code> next to the pipeline to use your team's.</>}</small></div>
        <div className="seg" role="group" aria-label="Report view">
          {(["preview", "markdown"] as const).map(v => <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)}>{v === "preview" ? "Preview" : "Markdown"}</button>)}
        </div>
      </header>
      <div className="rbody">
        {error ? <p className="err" role="alert">{error}</p>
          : md === null ? <p className="small">Building the report…</p>
          : view === "preview" ? <div className="md"><Markdown text={md} /></div>
          : <pre className="mono">{md}</pre>}
      </div>
      <footer>
        <span role="status" className="small">{note}</span>
        <button type="button" className="gbtn" disabled={md === null} onClick={download}>Download .md</button>
        <button type="button" className="gbtn p" disabled={md === null} onClick={copy}>Copy markdown</button>
        <button type="button" className="gbtn" onClick={() => ref.current?.close()}>Close</button>
      </footer>
    </dialog>
  )
}
