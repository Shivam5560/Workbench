import { useEffect, useRef, useState } from "react"
import { MessageBox } from "./Composer"
import { Diff, Ico } from "./Feed"
import { Transcript } from "./Transcript"
import { agentName, fmtT, stepSecs, usd, type RunUI, type Step } from "./reducer"

const KIND = { agent: "Agent step", gate: "Gate", check: "Check", action: "Action", input: "Input step" }
const STATE = { done: "Done", run: "Live", ask: "Waiting for you", wait: "Not started", failed: "Failed" }
const CHIP = { done: "done", run: "", ask: "ask", wait: "paused", failed: "failed" }
const CONTEXT: Record<string, string> = {
  "claude-code": "Reads CLAUDE.md, skills, hooks and MCP servers",
  codex: "Reads AGENTS.md and the Codex config",
  "github-copilot": "Reads the Copilot instructions file",
}

// Files a step touched, from its tool rows' diff counts.
function filesOf(s: RunUI, id: string): [string, number, number][] {
  const m = new Map<string, [number, number]>()
  for (const f of s.feed) if (f.step === id && f.diff && f.target) {
    const [a, d] = m.get(f.target) ?? [0, 0]
    m.set(f.target, [a + f.diff[0], d + f.diff[1]])
  }
  return [...m].map(([p, [a, d]]) => [p, a, d])
}

type Props = {
  state: RunUI; step: Step; now: number; onClose: () => void
  send: (id: string, text: string) => void; followUp: (id: string, text: string) => void
}

// Opens in place of the transcript panel (non-modal) when a station is clicked.
export function StepPanel({ state, step: s, now, onClose, send, followUp }: Props) {
  const [tab, setTab] = useState<"log" | "files" | "prompt">("log")
  const close = useRef<HTMLButtonElement>(null)
  const body = useRef<HTMLDivElement>(null)
  useEffect(() => { close.current?.focus({ preventScroll: true }) }, [s.id])
  useEffect(() => { setTab("log") }, [s.id])
  const gate = s.type === "gate" || s.type === "input", live = s.status === "run" || s.status === "ask"
  const items = state.feed.filter(e => e.step === s.id)
  useEffect(() => { if (body.current) body.current.scrollTop = body.current.scrollHeight }, [items.length, tab])
  const files = filesOf(state, s.id)
  const back = state.steps.find(x => x.id === s.on_send_back)
  const paused = state.run.status === "paused"
  const talks = s.type === "agent" || s.type === "action"
  const can = talks && (s.status === "done" || (live && !paused))
  const placeholder = s.status === "wait" ? "This step hasn't started yet."
    : s.status === "failed" ? "This step failed, so it can't take messages."
    : !can ? "Resume the run to send messages."
    : s.status === "done" ? `Ask ${s.name} a follow-up. Its session is resumed; the run doesn't change.`
    : `Message ${agentName(s.agent)} in ${s.name}`
  const secs = stepSecs(s, now)
  return (
    <aside className="drawer on" aria-label="Step details">
      <div className="dhead">
        <i className="bullet" style={{ ["--c" as string]: s.status === "ask" ? "var(--signal-red)" : "var(--line)" }}>{s.no}</i>
        <h3>{s.name}</h3>
        <button ref={close} className="xbtn" type="button" aria-label="Close" onClick={onClose}>
          <svg className="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" /></svg>
        </button>
        <div className="sub">
          <span className={"status " + CHIP[s.status]} style={{ height: 24, fontSize: 12.5 }}><i className="lamp" /><span>{STATE[s.status]}</span></span>
          <span>{KIND[s.type]}</span>
          {talks && <span>· {agentName(s.agent)}{s.model ? ` · ${s.model}` : ""}{s.effort ? ` · ${s.effort} effort` : ""}</span>}
          {s.type === "check" && s.prompt && <span>· <code>{s.prompt}</code></span>}
        </div>
      </div>
      {!gate && <>
        <div className="dstats">
          <div><span>Time</span><b className="num">{secs ? fmtT(secs) : "–"}</b></div>
          <div><span>Cost</span><b className="num">{s.cost ? usd(s.cost) : "–"}</b></div>
          <div><span>Tokens</span><b className="num">{s.tokens ? (s.tokens / 1000).toFixed(1) + "k" : "–"}</b></div>
          <div><span>Files changed</span><b className="num">{files.length || "–"}</b></div>
        </div>
        <div className="tabs">
          {([["log", live ? "Live transcript" : "Transcript"], ["files", "Files changed" + (files.length ? ` (${files.length})` : "")],
            ["prompt", "Instructions"]] as const).map(([k, l]) => (
            <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</button>
          ))}
        </div>
      </>}
      <div className="dbody" ref={body}>
        {gate ? (
          <div className="gaterec">
            <div><span>Decision</span><b>{s.status === "done" ? (s.type === "input" ? "Submitted" : "Approved") : s.status === "ask" ? "Waiting for you" : "Not reached yet"}</b></div>
            {s.type === "gate" && <>
              <div><span>Who decides</span>You (the person who started the run)</div>
              <div><span>If sent back</span>Goes to {back?.name ?? "–"}</div>
            </>}
            <div><span>Audit</span>Every decision and note is kept in the run's audit log.</div>
          </div>
        ) : tab === "log" ? (
          <Transcript runId={state.run.id} step={s.id} tick={items.length} />
        ) : tab === "files" ? (
          files.length ? <ul className="files">{files.map(([p, a, d]) => <li key={p}><Ico n="read" /><code>{p}</code><Diff d={[a, d]} /></li>)}</ul>
            : <p style={{ padding: "20px 22px", color: "var(--ink-3)", margin: 0 }}>No files changed yet.</p>
        ) : <>
          <div className="prompt"><h5>Instructions from {state.run.pipeline_file.split("/").pop()}</h5>{s.prompt}</div>
          {talks && <div className="prompt"><h5>Context the agent gets</h5>{CONTEXT[s.agent ?? ""] ?? agentName(s.agent)}.</div>}
        </>}
      </div>
      {!gate && (
        <MessageBox key={s.id} enabled={can} placeholder={placeholder} label="Message to this step"
          hint={s.status === "done" ? "Follow-ups are kept in the audit log" : "Enter to send"}
          onSend={t => { setTab("log"); (s.status === "done" ? followUp : send)(s.id, t) }} />
      )}
    </aside>
  )
}
