import { useEffect, useState, type ReactNode } from "react"
import { MessageBox } from "./Composer"
import { Diff } from "./Feed"
import { DiffView, FileRow } from "./FileDiff"
import { Usage, fmtTokens } from "./Usage"
import { Transcript, type Sub } from "./Transcript"
import { agentName, ENDED, fmtT, stepSecs, usd, type RunUI, type Step } from "./reducer"

const KIND = { agent: "Agent step", gate: "Gate", check: "Check", action: "Action", input: "Input step" }
const STATE = { done: "Done", run: "Live", ask: "Waiting for you", wait: "Not started", failed: "Failed" }
const CHIP = { done: "done", run: "", ask: "ask", wait: "paused", failed: "failed" }
const CONTEXT: Record<string, string> = {
  "claude-code": "Reads CLAUDE.md, skills, hooks and MCP servers",
  codex: "Reads AGENTS.md and the Codex config",
  "github-copilot": "Reads the Copilot instructions file",
}
// what the step's session loads: its context level changes it for Claude Code, and "lean" for Copilot
export function loads(agent: string | null, context?: string | null): string {
  if (agent === "claude-code" && context === "lean") return "Reads CLAUDE.md and has basic file and shell tools only"
  if (agent === "claude-code" && context === "project") return "Reads the project's CLAUDE.md, settings and MCP servers"
  if (agent === "github-copilot" && context === "lean") return "Reads the Copilot instructions file, with fewer tools"
  return CONTEXT[agent ?? ""] ?? agentName(agent)
}
// Codex and GitHub Copilot run as one-shot CLIs: only Claude Code takes messages during a step.
const STEERABLE = new Set(["claude-code"])

// A path inside the run's worktree (<home>/worktrees/<project>/<branch>/...), shown from the worktree root.
export const inWorktree = (p: string) => p.match(/[/\\]worktrees[/\\][^/\\]+[/\\][^/\\]+[/\\](.+)$/)?.[1].replace(/\\/g, "/") ?? p

const WROTE = /^(edit|creat|wr|sav)/i // tool verbs that change a file
type Changed = [path: string, counts: [number, number] | null] // null: the agent didn't say (Codex)

// Files a step touched, from its tool rows: Claude Code gives line counts, Codex only names the file.
export function filesOf(s: RunUI, id: string): Changed[] {
  const m = new Map<string, [number, number] | null>()
  for (const f of s.feed) if (f.step === id && f.target && (f.diff || WROTE.test(f.verb ?? ""))) {
    const k = inWorktree(f.target), was = m.get(k)
    m.set(k, f.diff ? [(was?.[0] ?? 0) + f.diff[0], (was?.[1] ?? 0) + f.diff[1]] : was ?? null)
  }
  return [...m]
}

// The step the lower panels show when you haven't picked one on the graph: the one asking you,
// else the one working, else the last one that ran.
export function defaultStep(s: RunUI): Step | undefined {
  const ask = s.pending[0] && s.steps.find(x => x.id === s.pending[0].step_id)
  return ask ?? s.steps.find(x => x.status === "ask") ?? s.steps.find(x => x.status === "run")
    ?? [...s.steps].reverse().find(x => x.status !== "wait") ?? s.steps[0]
}

type Props = {
  state: RunUI; step: Step; now: number
  send: (id: string, text: string, to?: string) => void; followUp: (id: string, text: string) => void
  turn?: ReactNode // the Your turn panel; shown on the right only while something waits for you
  onRerun?: (stepId: string, note?: string) => Promise<void> // a new run from this station (an ended run only); note: iterate
  stopSub?: (stepId: string, task: string) => void
}

// The run view's lower row for the station picked on the graph: its details, its transcript, then
// Your turn when the run needs you, else the files it changed and its instructions.
export function StepPanel({ state, step: s, now, send, followUp, turn, onRerun, stopSub }: Props) {
  const [target, setTarget] = useState<Sub | null>(null) // a running subagent picked in the transcript
  const [tab, setTab] = useState<"files" | "prompt">("files")
  const [rerunErr, setRerunErr] = useState("")
  const [found, setFound] = useState<string | null>(null) // Iterate: what testing found; null = box closed
  useEffect(() => { setRerunErr(""); setFound(null) }, [s.id])
  const rerun = (note?: string) => { setRerunErr(""); onRerun?.(s.id, note).catch((e: Error) => setRerunErr(e.message)) }
  const [big, setBig] = useState(false) // the transcript and its message box fill the window
  useEffect(() => {
    if (!big) return
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setBig(false) }
    document.addEventListener("keydown", esc)
    return () => document.removeEventListener("keydown", esc)
  }, [big])
  const [openFile, setOpenFile] = useState<string | null>(null) // a changed file whose diff takes the middle column
  useEffect(() => { setOpenFile(null) }, [s.id])
  const gate = s.type === "gate" || s.type === "input", live = s.status === "run" || s.status === "ask"
  const items = state.feed.filter(e => e.step === s.id)
  const files = filesOf(state, s.id)
  const back = state.steps.find(x => x.id === s.on_send_back)
  const paused = state.run.status === "paused"
  const talks = s.type === "agent" || s.type === "action"
  const steerable = STEERABLE.has(s.agent ?? "")
  const can = talks && (s.status === "done" || (live && !paused && steerable))
  const placeholder = s.status === "wait" ? "This step hasn't started yet."
    : s.status === "failed" ? "This step failed, so it can't take messages."
    : live && !steerable ? `${agentName(s.agent)} can't take messages during a step. Ask it a follow-up when it finishes.`
    : !can ? "Resume the run to send messages."
    : s.status === "done" ? `Ask ${s.name} a follow-up. Its session is resumed; the run doesn't change.`
    : target ? `Message ${target.name}. The main agent forwards it.`
    : `Message ${agentName(s.agent)} in ${s.name}`
  const secs = stepSecs(s, now), subs = Object.values(s.subagents ?? {}), c = s.carried
  return <>
    <section className="panel sdet" aria-label="Step details">
      <div className="dhead">
        <i className="bullet" style={{ ["--c" as string]: s.status === "ask" ? "var(--signal-red)" : "var(--line)" }}>{s.no}</i>
        <h3>{s.name}</h3>
        <div className="sub">
          <span className={"status " + CHIP[s.status]} style={{ height: 24, fontSize: 12.5 }}><i className="lamp" /><span>{STATE[s.status]}</span></span>
          <span>{KIND[s.type]}</span>
        </div>
      </div>
      <dl className="dmeta">
        {talks && <><dt>Agent</dt><dd>{agentName(s.agent)}</dd></>}
        {talks && <><dt>Model</dt><dd>{s.model ?? "Agent's default"}</dd></>}
        {talks && s.effort && <><dt>Effort</dt><dd>{s.effort}</dd></>}
        {talks && s.context && s.context !== "full" && <><dt>Context</dt><dd>{s.context}</dd></>}
        {s.type === "check" && s.prompt && <><dt>Runs</dt><dd><code>{s.prompt}</code></dd></>}
        {s.type === "check" && <><dt>Machine</dt><dd>{s.machine ?? "This computer"}</dd></>}
        {!gate && <>
          {c ? <>
            <dt>Time</dt><dd className="num">{c.secs ? fmtT(c.secs) : "–"} <small>in run {s.carried_from}</small></dd>
            <dt>Cost</dt><dd className="num">{c.usd
              ? <Usage label={`Cost breakdown of ${s.name} in run ${s.carried_from}`} rows={c.models}>{usd(c.usd)}</Usage> : "–"} <small>not counted again</small></dd>
            <dt>Tokens</dt><dd className="num">{c.tokens
              ? <Usage label={`Token breakdown of ${s.name} in run ${s.carried_from}`} rows={c.models}>{fmtTokens(c.tokens)}</Usage> : "–"}</dd>
          </> : <>
            <dt>Time</dt><dd className="num">{secs ? fmtT(secs) : "–"}</dd>
            <dt>Cost</dt><dd className="num">{s.cost || s.tokens
              ? <Usage label={`Cost breakdown of ${s.name}`} rows={s.usage}>{s.cost ? usd(s.cost) : "–"}</Usage> : "–"}</dd>
            <dt>Tokens</dt><dd className="num">{s.tokens
              ? <Usage label={`Token breakdown of ${s.name}`} rows={s.usage}>{fmtTokens(s.tokens)}</Usage> : "–"}</dd>
            {!!s.usage?.length && <><dt title="New: entered or left a model for the first time. Cached: sent again, at a far lower price.">New / cached</dt>
              <dd className="num">{fmtTokens(s.usage.reduce((n, r) => n + r.input + r.write + r.output, 0))} / {fmtTokens(s.usage.reduce((n, r) => n + r.cached, 0))}</dd></>}
            {s.context_report && <><dt>Peak context</dt>
              <dd className="num">{fmtTokens(s.context_report.peak)} <small>first call {fmtTokens(s.context_report.first)}, {s.context_report.calls} calls</small></dd></>}
          </>}
          <dt>Files changed</dt><dd className="num">{files.length || "–"}</dd>
          {subs.length > 0 && <><dt>Subagents running</dt><dd>{subs.map(n => <div key={n}>{n}</div>)}</dd></>}
        </>}
        {gate && <>
          <dt>Decision</dt><dd>{s.status === "done" ? (s.type === "input" ? "Submitted" : "Approved") : s.status === "ask" ? "Waiting for you" : "Not reached yet"}</dd>
          {s.type === "gate" && <><dt>Who decides</dt><dd>You (the person who started the run)</dd>
            <dt>If sent back</dt><dd>Goes to {back?.name ?? "–"}</dd></>}
        </>}
      </dl>
      {!c && !!s.context_report?.largest.length && <details className="dctx filled">
        <summary>What filled the context</summary>
        <ol>{s.context_report.largest.map((r, i) => <li key={i}><b className="num">{fmtTokens(r.chars)} chars</b> {r.name} <code title={r.target}>{inWorktree(r.target)}</code></li>)}</ol>
      </details>}
      {talks && <p className="dctx">{loads(s.agent, s.context)}. {s.session === "continue" ? "Continues the earlier session of this agent." : "Runs in its own session."}</p>}
      {s.carried_from && <p className="dctx">Carried from run {s.carried_from}. It didn't run again: its transcript and figures are from that run.</p>}
      {onRerun && ENDED.includes(state.run.status) && <div className="dctx">
        {found === null ? <>
          <button type="button" className="gbtn" onClick={() => setFound("")}>Iterate from here</button>{" "}
          <button type="button" className="gbtn" onClick={() => rerun()}>Re-run from here</button>
        </> : <div className="iterate">
          <textarea aria-label="What testing found" autoFocus value={found} onChange={e => setFound(e.target.value)}
            placeholder="What did testing find? Each step from here runs again with this, in its earlier session, on the same branch." />
          <button type="button" className="gbtn" disabled={!found.trim()} onClick={() => rerun(found)}>Start the next round</button>{" "}
          <button type="button" className="gbtn" onClick={() => setFound(null)}>Cancel</button>
        </div>}
        {rerunErr && <p role="alert">{rerunErr}</p>}
      </div>}
    </section>

    {openFile && !turn ? (
      <section className="panel" aria-label={`Diff of ${openFile}`}>
        <div className="phead">
          <h3 className="fd-title"><code>{openFile}</code>{(() => { const c = files.find(x => x[0] === openFile)?.[1]; return c && <Diff d={c} /> })()}</h3>
          <button type="button" className="gbtn fd-back" onClick={() => setOpenFile(null)}>Back to transcript</button>
        </div>
        <div className="dbody"><DiffView runId={state.run.id} path={openFile} tick={items.length} /></div>
      </section>
    ) : <section className={"panel" + (big ? " tx-full" : "")} aria-label="Transcript" aria-modal={big || undefined} role={big ? "dialog" : undefined}>
      <div className="phead"><h3>{live ? "Live transcript" : "Transcript"} · {s.no} {s.name}{s.carried_from ? ` · from run ${s.carried_from}` : ""}</h3>
        <button type="button" className="tx-size" onClick={() => setBig(b => !b)} aria-pressed={big}
          aria-label={big ? "Back to normal size" : "Full screen"} title={big ? "Back to normal size (Esc)" : "Full screen"}>
          <svg viewBox="0 0 16 16" aria-hidden="true">{big
            ? <path d="M6 2v4H2M10 2v4h4M6 14v-4H2M10 14v-4h4" />
            : <path d="M2 6V2h4M14 6V2h-4M2 10v4h4M14 10v4h-4" />}</svg>
        </button></div>
      <div className="dbody">
        {gate
          ? <div className="gaterec"><div><span>Audit</span>Every decision and note is kept in the run's audit log.</div></div>
          : <Transcript runId={s.carried_from ?? state.run.id} step={s.id} tick={items.length} running={s.status === "run"}
              onTarget={setTarget} onStop={stopSub && (task => stopSub(s.id, task))} />}
      </div>
      {talks && (
        <MessageBox key={s.id} enabled={can} placeholder={placeholder} label="Message to this step"
          project={state.run.project_path} agent={s.agent} context={s.context}
          hint={s.status === "done" ? "Follow-ups are kept in the audit log" : "Enter to send"}
          onSend={t => (s.status === "done" ? followUp(s.id, t) : send(s.id, t, target?.name))} />
      )}
    </section>}

    {turn ?? (
      <section className="panel" aria-label="Files and instructions">
        <div className="tabs">
          {([["files", "Files changed" + (files.length ? ` (${files.length})` : "")], ["prompt", "Instructions"]] as const).map(([k, l]) => (
            <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</button>
          ))}
        </div>
        <div className="dbody">
          {tab === "files" ? (
            files.length ? <ul className="files">{files.map(([p, c]) => <FileRow key={p} path={p} counts={c} open={openFile === p}
                onOpen={() => setOpenFile(openFile === p ? null : p)} />)}</ul>
              : <p className="dnone">{gate ? "Gates and inputs don't change files."
                : s.carried_from ? `Its changes were made in run ${s.carried_from}. The transcript shows each edit.` : "No files changed yet."}</p>
          ) : s.prompt
            ? <div className="prompt"><h5>Instructions from {state.run.pipeline_file.split("/").pop()}</h5>{s.prompt}</div>
            : <p className="dnone">{gate ? "A gate has no instructions: you decide." : "No instructions."}</p>}
        </div>
      </section>
    )}
  </>
}
