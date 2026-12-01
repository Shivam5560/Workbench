// While the run waits for you, the lower row is one Your turn panel: your decision, what you're deciding on,
// and the files it changed. The details, transcript and files panels come back once you answer.
import type { ReactNode } from "react"
import { FileRow } from "./FileDiff"
import { Markdown } from "./Markdown"
import { type Ask, type RunUI, type Step } from "./reducer"
import { filesOf } from "./StepPanel"

// A gate or input step reviews the work before it: its send-back step, else the last agent step before it.
// Every other ask (a question, a permission, a failed check) is about the step asking.
export function reviewedStep(s: RunUI, ask: Ask): Step | undefined {
  const st = s.steps.find(x => x.id === ask.step_id)
  if (!st || (ask.kind !== "gate" && ask.kind !== "input")) return st
  const back = s.steps.find(x => x.id === st.on_send_back)
  return back ?? s.steps.slice(0, s.steps.indexOf(st)).reverse().find(x => x.type !== "gate" && x.type !== "input")
}

const lastReply = (s: RunUI, id: string) => [...s.feed].reverse().find(f => f.step === id && f.kind === "reply")?.text

type Props = { state: RunUI; ask: Ask; turn: ReactNode; onTranscript: (stepId: string | null) => void } // shows the usual panels for that station

export function TurnPanel({ state, ask, turn, onTranscript }: Props) {
  const r = reviewedStep(state, ask), review = ask.kind === "gate" || ask.kind === "input"
  const text = r && (review ? r.output ?? lastReply(state, r.id) : lastReply(state, r.id) ?? r.output)
  const files = r ? filesOf(state, r.id) : []
  return (
    <div className={"turnrow" + (ask.kind === "question" || ask.kind === "input" ? " form" : "")}>
      {turn}
      <section className="panel" aria-label="Context">
        <div className="phead">
          <h3>{review ? "What you're reviewing" : ask.kind === "check_failed" ? "What failed" : "Why it's asking"}</h3>
          {r && <span className="tsub">{r.no} {r.name} · {ask.kind === "check_failed" ? "end of its output" : "last message"}</span>}
          <button type="button" className="gbtn tlink" onClick={() => onTranscript(r?.id ?? null)}>Full transcript</button>
        </div>
        <div className="dbody treview">
          {text ? (ask.kind === "check_failed" ? <pre>{text}</pre> : <Markdown text={text} />)
            : <p className="dnone">{r ? `${r.name} has no message yet.` : "Nothing to review yet."}</p>}
        </div>
      </section>
      <section className="panel" aria-label="Files changed">
        <div className="phead"><h3>Files changed{files.length ? ` (${files.length})` : ""}</h3></div>
        <div className="dbody">
          {files.length ? <ul className="files">{files.map(([p, c]) => <FileRow key={p} path={p} counts={c} open={false} onOpen={() => onTranscript(r!.id)} />)}</ul>
            : <p className="dnone">No files changed.</p>}
        </div>
      </section>
    </div>
  )
}
