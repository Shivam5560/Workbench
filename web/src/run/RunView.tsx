import { Usage, fmtTokens } from "./Usage"
import { useEffect, useState } from "react"
import { getPipelines, rerunFrom, type PipelineInfo, type Project } from "../api"
import { RunGraph, type GraphLayout, type Overlay } from "../lineMap/RunGraph"
import { Timeline } from "../lineMap/Timeline"
import { Flap } from "../board/Flap"
import { PersonMark } from "../shell/Shell"
import { KIND_SUB, type StationIn } from "../lineMap/layout"
import { agentName, ENDED, fmtT, plural, stepSecs, usd, type RunUI } from "./reducer"
import { StationCard } from "./StationCard"
import { defaultStep, StepPanel } from "./StepPanel"
import { ReportDialog } from "./ReportDialog"
import { TurnPanel } from "./TurnPanel"
import { useRun } from "./useRun"
import { firstAsk, waitingFor, YourTurn } from "./YourTurn"
import "./run.css"

const I = {
  pause: <path d="M5.5 3v10M10.5 3v10" />, play: <path d="M5 3l8 5-8 5z" />,
  stop: <rect x="3.5" y="3.5" width="9" height="9" rx="1.5" />,
  run: <><rect x="1.8" y="2.8" width="12.4" height="10.4" rx="2" /><path d="M4.5 6.5l2 1.5-2 1.5M8 10h3.5" /></>,
  branch: <><circle cx="4.5" cy="3.5" r="1.7" /><circle cx="4.5" cy="12.5" r="1.7" /><circle cx="11.5" cy="5.5" r="1.7" /><path d="M4.5 5.2v5.6M11.5 7.2c0 2.5-2.5 3-7 3.6" /></>,
  clock: <><circle cx="8" cy="8" r="6" /><path d="M8 4.8V8l2.2 1.5" /></>,
  doc: <><path d="M4 1.8h5.2L12 4.6v9.6H4z" /><path d="M9 1.8v3h3M6 8h4M6 10.6h4" /></>,
}
const Icon = ({ n }: { n: keyof typeof I }) => <svg className="i" viewBox="0 0 16 16" aria-hidden="true">{I[n]}</svg>

const lower = (t: string) => t.charAt(0).toLowerCase() + t.slice(1)
const KEY = /\b[A-Z][A-Z0-9]+-\d+\b/

const cap = (w: string) => w.charAt(0).toUpperCase() + w.slice(1)
// The status chip's flap word, per chip class.
const BOARD: Record<string, string> = { ask: "Your turn", done: "Arrived", failed: "Failed", paused: "Held", "": "Working" }
// The status chip, in words.
function status(s: RunUI): [string, string] {
  const st = s.run.status, ask = firstAsk(s), step = ask && s.steps.find(x => x.id === ask.step_id)
  if (st === "paused") return ["paused", "Paused"]
  if (st === "done") return ["done", "Done"]
  if (st === "failed") return ["failed", "Failed"]
  if (st === "stopped") return ["paused", "Stopped"]
  if (st === "queued") return ["paused", s.queuePosition ? `Queued · ${s.queuePosition} ahead in this folder` : "Starting · setting up the run"]
  if (ask && step) {
    const tool = ask.payload.tool
    return ["ask", "Your turn · " + (
      ask.kind === "permission" ? (tool === "Bash" || !tool ? "an agent is asking to run a command" : `an agent is asking to use ${tool}`)
      : ask.kind === "folder" ? (ask.payload.write ? "an agent wants to change files in a linked folder" : "an agent wants to read a linked folder")
      : ask.kind === "gate" ? `ready for ${lower(step.name)}`
      : ask.kind === "question" ? "an agent is asking you a question"
      : ask.kind === "input" ? `${step.name} is waiting for your input`
      : ask.kind === "check_failed" ? `${step.name} failed`
      : "the run has used its budget")]
  }
  const names = s.steps.filter(x => x.status === "run").map(x => x.name)
  return ["", names.length ? `Agents are working on ${names.join(" and ")}` : "Running"]
}

// A station a teammate reviews or does: who, and how far they are.
function teamSub(s: RunUI["steps"][number]): string | null {
  const x = s.shared
  if (!x) return null
  if (x.kind === "handed") return s.status === "done" ? `Done by ${x.from_name}` : null
  if (x.kind === "review") return x.state === "answered" ? (s.status === "done" ? `Approved by ${x.by ?? x.to_name}` : null)
    : s.status === "ask" ? `${x.to_name} reviews` : null
  if (s.status === "failed" || s.status === "done") return s.status === "done" ? `Done by ${x.to_name}` : null
  const p = x.progress
  return x.state === "accepted" ? `With ${x.to_name}${p ? ` · ${p.done}/${p.total}` : ""}` : `Waiting for ${x.to_name}`
}

const clock = (t: number) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false })

type Props = { runId: number; project: Project; onYourTurn: (on: boolean) => void; onOpenRun?: (runId: number) => void
  onAgents?: (agents: string[]) => void } // the agents this run's steps use, for the sidebar's plan limits

export function RunView({ runId, project, onYourTurn, onOpenRun, onAgents }: Props) {
  const { state, error, answer, send, followUp, pause, resume, stop, stopSub } = useRun(runId)
  const [now, setNow] = useState(() => Date.now() / 1000)
  const [sel, setSel] = useState<string | null>(null)
  const [hover, setHover] = useState<{ id: string; el: SVGGElement } | null>(null)
  const [pipe, setPipe] = useState<PipelineInfo | null>(null)
  const [mode, setMode] = useState<GraphLayout>("topology")
  const [overlay, setOverlay] = useState<Overlay>("none")
  const [view, setView] = useState<"map" | "timeline">("map")
  const [peek, setPeek] = useState<string | null>(null) // the ask you opened the transcript for
  const [showReport, setShowReport] = useState(false)
  const ended = !!state && ENDED.includes(state.run.status)
  const pending = !!state && state.pending.length > 0

  useEffect(() => {
    if (ended) return
    const t = setInterval(() => setNow(Date.now() / 1000), 1000)
    return () => clearInterval(t)
  }, [ended])
  const file = state?.run.pipeline_file
  useEffect(() => {
    if (file) getPipelines(project.key).then(r => setPipe(r.pipelines.find(p => p.file === file) ?? null)).catch(() => {})
  }, [project.key, file])
  useEffect(() => { onYourTurn(pending) }, [pending, onYourTurn])
  const agentsKey = [...new Set(state?.steps.map(s => s.agent).filter(Boolean))].sort().join(",")
  useEffect(() => { if (state) onAgents?.(agentsKey ? agentsKey.split(",") : []) }, [agentsKey, !!state]) // eslint-disable-line react-hooks/exhaustive-deps
  // An open ask shows its step, unless you picked a station after that ask appeared. Derived, not stored:
  // replaying a finished run's history passes through old asks and must leave nothing picked.
  const ask0 = state?.pending[0]
  const [pickedDuring, setPickedDuring] = useState<string | null>(null) // the ask open when you last picked
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setSel(null) }
    document.addEventListener("keydown", esc)
    return () => document.removeEventListener("keydown", esc)
  }, [])

  if (!state) return <div className="view">{error ? <p className="err" role="alert">{error}</p> : null}</div>

  const { run, steps } = state
  const t = (run.ended_at ?? now)
  const [cls, words] = status(state)
  const ask = firstAsk(state)
  const key = (run.title.match(KEY) ?? run.branch?.match(KEY))?.[0]
  const agents = [...new Set(steps.filter(s => s.agent).map(s => agentName(s.agent)))].join(" + ")
  const stations: StationIn[] = steps.map(s => ({
    id: s.id, no: s.no, name: s.name, type: s.type, parallelGroup: s.parallel_group, backTo: s.on_send_back ?? s.on_fail ?? null, state: s.status, loopOn: state.reworking.includes(s.id),
    stage: s.stage ?? null, secs: stepSecs(s, t), cost: s.cost, tokens: s.tokens,
    sub: teamSub(s) ?? (s.assign && s.status === "wait" ? `For ${s.assign.split("@")[0]}` : null) ?? (s.status === "ask" ? "Your turn" : s.status === "run" ? "Working · " + fmtT(stepSecs(s, t)) + (Object.keys(s.subagents ?? {}).length ? " · " + plural(Object.keys(s.subagents!).length, "subagent") : "")
      : s.status === "done" ? (s.skipped ? "Skipped" : s.type === "gate" ? "Approved" : fmtT(stepSecs(s, t))) : s.status === "failed" ? "Failed" : s.machine ? `On ${s.machine}` : KIND_SUB[s.type]),
  }))
  const asked = ask0 && pickedDuring !== ask0.ask_id ? steps.find(s => s.id === ask0.step_id) : undefined
  const step = asked ?? steps.find(s => s.id === sel) ?? defaultStep(state)
  const tipStep = hover && hover.id !== step?.id ? steps.find(s => s.id === hover.id) : undefined
  const canPause = !ended && run.status !== "queued"
  // the stage is where the run is: the step asking you (a failed check asks too), else the one working
  const live = steps.find(s => s.id === ask?.step_id) ?? steps.find(s => s.status === "ask") ?? steps.find(s => s.status === "run")
  const stageNames = [...new Set(steps.map(s => s.stage).filter(Boolean))] as string[]
  const stageNow = live?.stage ?? (ended ? null : steps.find(s => s.status === "wait")?.stage)

  return (
    <div className="view">
      <header className="head">
        <div className="crumbs">{project.name} <span>/</span> Runs <span>/</span> <b>Run {run.id}</b></div>
        <div className="kpis">
          <Usage label="Run cost breakdown" rows={state.usage}><span>Cost of {usd(run.budget_usd)} budget</span><b className="num">{usd(run.cost_usd)}</b>
            <span className="meter" title={`The run pauses and asks you before it goes over ${usd(run.budget_usd)}`}>
              <i style={{ transform: `scaleX(${Math.min(1, run.cost_usd / run.budget_usd)})` }} /></span></Usage>
          <Usage label="Run token breakdown" rows={state.usage}><span>Tokens</span><b className="num">{fmtTokens(run.tokens)}</b></Usage>
          {state.earlier && <div title={`This run plus the ${state.earlier.runs} it was started from: ${usd(state.earlier.usd)} and ${fmtTokens(state.earlier.tokens)} tokens before it`}>
            <span>All {state.earlier.runs + 1} rounds</span><b className="num">{usd(state.earlier.usd + run.cost_usd)}</b></div>}
          <div><span>Sent back</span><b className="num">{state.sentBack}</b></div>
          <div title={`Started at ${clock(run.started_at)}`}><span><Icon n="clock" />Since {clock(run.started_at)}</span><b className="num">{fmtT(t - run.started_at)}</b></div>
        </div>
        <div className="hact">
          <button className="gbtn" type="button" onClick={() => setShowReport(true)} title="A summary with evidence, to attach to a ticket or pull request"><Icon n="doc" />Report</button>
          <button className="gbtn" type="button" disabled={!canPause} onClick={run.status === "paused" ? resume : pause}>
            <Icon n={run.status === "paused" ? "play" : "pause"} />{run.status === "paused" ? "Resume" : "Pause"}
          </button>
          <button className="gbtn" type="button" disabled={ended} onClick={stop}><Icon n="stop" />Stop</button>
        </div>
        <div className="title"><h2>{run.title}</h2>{key && <span className="key">{key}</span>}
          {run.from_run && <button type="button" className="gbtn from" onClick={() => onOpenRun?.(run.from_run!)}
            title={`${state.iterates ? "Another round of" : "Started from"} run ${run.from_run}${run.from_step ? ` at ${state.steps.find(x => x.id === run.from_step)?.name ?? run.from_step}` : ""}`}>
            {state.iterates ? "Round after" : "From"} run {run.from_run}</button>}</div>
        <div className="metaline">
          <span className={"status " + cls}>{/* the run's row on the departures board: status, where it is now, then the sentence */}
            <i className="lamp" /><Flap decor text={BOARD[cls] ?? "Working"} size={9} />
            {live && !ended && <><small>at</small><Flap decor text={live.name} size={Math.min(16, live.name.length)} tone={live.status === "ask" ? "blue" : "amber"} /></>}
            <span>{cap(words.replace(/^Your turn · /, ""))}</span></span>
          {agents && <span><Icon n="run" />{agents}</span>}
          {stageNames.length > 0 && <span>Stage <b style={{ fontWeight: 600, color: "var(--ink)" }}>{stageNow ?? (run.status === "done" ? "all done" : "—")}</b>{stageNow && ` · ${stageNames.indexOf(stageNow) + 1} of ${stageNames.length}`}</span>}
          {run.branch && <span><Icon n="branch" />{run.branch}</span>}
        </div>
      </header>
      {error && <p className="err" role="alert">{error}</p>}
      {showReport && <ReportDialog runId={run.id} onClose={() => setShowReport(false)} />}

      <section className="mapcard" aria-label="Pipeline map">
        <div className="maphead">
          <div className="ln"><i className="bullet">{project.name.charAt(0).toUpperCase()}</i>{pipe?.name ?? ""}
            <small>{pipe?.default ? "default pipeline · " : ""}{steps.length} stations</small></div>
          <div className="legend2" aria-hidden="true">
            <span><i className="lg-a" />Done</span><span><i className="lg-r" />Agent working</span><span><PersonMark size={12} />Your task</span>
            <span><i className="lg-f" />Failed</span><span><i className="lg-w" />Ahead</span>
          </div>
          <div className="gtools">
            <div className="seg" role="group" aria-label="Run picture">
              {(["map", "timeline"] as const).map(v => <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)}>{v === "map" ? "Map" : "Timeline"}</button>)}
            </div>
            {view === "map" && <>
            <div className="seg" role="group" aria-label="Graph layout">
              {(["topology", "time"] as const).map(m => <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)}>{m === "topology" ? "Topology" : "Time"}</button>)}
            </div>
            <div className="seg" role="group" aria-label="Graph overlay">
              {(["none", "duration", "cost"] as const).map(o => <button key={o} type="button" aria-pressed={overlay === o} onClick={() => setOverlay(o)}>{o === "none" ? "Plain" : o === "duration" ? "Duration" : "Cost"}</button>)}
            </div>
            </>}
          </div>
        </div>
        {view === "timeline" ? <Timeline rows={steps.map(s => ({ id: s.id, name: s.name, you: s.type === "gate" || s.type === "input", spans: s.spans ?? [] }))}
          startedAt={run.started_at} now={t} sentBack={state.sentBack} selected={step?.id ?? null}
          onSelect={id => { setSel(id); setPickedDuring(state.pending[0]?.ask_id ?? null) }} /> : <RunGraph stations={stations} mode={mode} overlay={overlay} selected={step?.id ?? null} onSelect={id => { setHover(null); setSel(id); setPickedDuring(state.pending[0]?.ask_id ?? null) }}
          onHover={(id, el) => setHover(id && el ? { id, el } : null)} />}
        {tipStep && hover && <StationCard step={tipStep} el={hover.el} now={t} asking={state.pending.find(a => a.step_id === tipStep.id)?.kind} />}
      </section>

      {(() => {
        const turn = pending ? (
          <section className="panel" aria-label="Your turn">
            <div className="phead"><h3>Your turn</h3>
              <span className="live" style={ask ? { color: "var(--signal-red-text)" } : undefined}>{waitingFor(ask, now)}</span></div>
            <YourTurn state={state} onAnswer={answer} />
          </section>) : undefined
        // while the run waits for you, Your turn takes the whole row, unless you asked for the transcript
        if (ask && peek !== ask.ask_id)
          return <div className="low turn-on"><TurnPanel state={state} ask={ask} waiting={waitingFor(ask, now)} onTranscript={id => { setPeek(ask.ask_id); if (id) { setSel(id); setPickedDuring(ask.ask_id) } }}>
            <YourTurn state={state} onAnswer={answer} /></TurnPanel></div>
        return <div className="low">
          {step && <StepPanel state={state} step={step} now={t} send={send} followUp={followUp} stopSub={stopSub}
            onRerun={onOpenRun && ((id, note) => rerunFrom(runId, id, note).then(r => onOpenRun(r.run_id)))} turn={turn} />}
        </div>
      })()}
    </div>
  )
}
