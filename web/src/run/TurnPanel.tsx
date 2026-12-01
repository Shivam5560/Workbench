// While the run waits for you, the lower row is one Your turn panel; the details, transcript and files panels come
// back once you answer. A gate or input step (or a failed check) also shows what you're deciding on beside it.
// A question or permission is the agent's own: its last message sits in the card as a quote, so the card takes
// the middle too.
import { useState, type ReactNode } from "react"
import { FileRow } from "./FileDiff"
import { Markdown } from "./Markdown"
import type { Ask, RunUI, Step } from "./reducer"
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
const SIDE = new Set(["gate", "input", "check_failed"]) // asks whose subject needs a column of its own

type Props = { state: RunUI; ask: Ask; waiting: string; children: ReactNode; onTranscript: (stepId: string | null) => void }

export function TurnPanel({ state, ask, waiting, children, onTranscript }: Props) {
  const [all, setAll] = useState(false)
  const r = reviewedStep(state, ask), review = ask.kind === "gate" || ask.kind === "input", side = SIDE.has(ask.kind)
  const text = r && (review ? r.output ?? lastReply(state, r.id) : lastReply(state, r.id) ?? r.output)
  const files = r ? filesOf(state, r.id) : []
  const full = <button type="button" className="gbtn tlink" onClick={() => onTranscript(r?.id ?? null)}>Full transcript</button>
  return (
    <div className={"turnrow" + (side ? "" : " solo") + (ask.kind === "question" || ask.kind === "input" ? " form" : "")}>
      <section className="panel" aria-label="Your turn">
        <div className="phead"><h3>Your turn</h3><span className="live" style={{ color: "var(--signal-red-text)" }}>{waiting}</span></div>
        {!side && text && (
          <figure className="tquote">
            <figcaption><span className="no">{r!.no}</span>{r!.name} said{full}</figcaption>
            <blockquote className={all ? "" : "clamp"}><Markdown text={text} /></blockquote>
            {!all && text.length > 240 && <button type="button" className="tmore" onClick={() => setAll(true)}>Show all</button>}
          </figure>)}
        <div className="turnbody">{children}</div>
      </section>
      {side && (
        <section className="panel" aria-label="Context">
          <div className="phead">
            <h3>{review ? "What you're reviewing" : "What failed"}</h3>
            {r && <span className="tsub">{r.no} {r.name} · {review ? "last message" : "end of its output"}</span>}
            {full}
          </div>
          <div className="dbody treview">
            {text ? (review ? <Markdown text={text} /> : <pre>{text}</pre>)
              : <p className="dnone">{r ? `${r.name} has no message yet.` : "Nothing to review yet."}</p>}
          </div>
        </section>)}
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
