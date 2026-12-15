// The run screen's state, rebuilt from the run's event log (replayed from seq 0, then live).
// The snapshot only gives structure (stations, title, budget); statuses, totals, asks and the feed come from events,
// so a replay never counts anything twice.
import type { StationState } from "../lineMap/layout"
import { addRows, type UsageRow } from "./Usage"

export type RunStatus = "queued" | "running" | "waiting" | "paused" | "failed" | "stopped" | "done"
export type RunRow = {
  id: number; project_path: string; pipeline_file: string; title: string; slot_key: string; status: RunStatus
  started_at: number; ended_at: number | null; cost_usd: number; tokens: number; budget_usd: number; branch: string | null
  from_run?: number | null; from_step?: string | null // a re-run: the run and step it started from
}
export type StepType = "agent" | "gate" | "check" | "action" | "input"
// What filled a step's context (Claude Code): its model calls, size at the first and largest one, biggest tool results.
export type ContextReport = { calls: number; first: number; peak: number; largest: { name: string; target: string; chars: number }[] }
export function mergeContext(a: ContextReport | null | undefined, b: ContextReport): ContextReport { // as workbench.usage.merge_context
  if (!a) return b
  return { calls: a.calls + b.calls, first: a.first, peak: Math.max(a.peak, b.peak), largest: [...a.largest, ...b.largest].sort((x, y) => y.chars - x.chars).slice(0, 5) }
}
export type SnapStep = {
  context_report?: ContextReport | null
  id: string; no: string; name: string; type: StepType; agent: string | null; model?: string | null; effort?: string | null; context?: string | null; session?: string | null; machine?: string | null; status: string; secs: number; cost: number
  parallel_group: number | null; on_send_back: string | null; on_fail?: string | null; prompt: string | null; stage?: string | null
  carried_from?: number | null // a re-run copied this station from that run; it didn't run again
  assign?: string | null // a teammate's git email (handoff.py)
  shared?: SharedState | null
}
// A station's review or hand-off: asked of a teammate, or handed to this run by one (runner.fold's `shared`).
export type SharedState = {
  kind: "review" | "handoff" | "handed"; state?: string; to_name?: string; from_name?: string; by?: string | null
  head?: string; ask_id?: string; progress?: { done: number; total: number } | null
}
export type AskKind = "permission" | "folder" | "gate" | "check_failed" | "budget" | "question" | "input"
export type Ask = { ask_id: string; kind: AskKind; step_id: string; payload: Record<string, any>; at: number }
// earlier: what the runs this one was re-run or iterated from spent, all the way back
export type Earlier = { runs: number; usd: number; tokens: number }
export type Snapshot = { run: RunRow; steps: SnapStep[]; pending: unknown[]; queue_position: number; earlier?: Earlier | null }
export type ServerEvent = {
  seq: number; ts: number; actor: "you" | "workbench" | "agent"; kind: string; step_id: string | null
  data: Record<string, any>
}

export type Step = Omit<SnapStep, "status" | "secs"> & {
  status: StationState; skipped?: boolean; tokens: number; start: number | null; end: number | null; usage?: UsageRow[]
  subagents?: Record<string, string> // background subagents still running: id -> name
  output?: string // its result: an agent's last message, a check's command output
  carried?: { usd: number; tokens: number; secs: number; models: UsageRow[] } // what it took in the run it came from
  live?: { usd: number; tokens: number } // the running estimate already in cost and tokens, until its usage comes
  spans?: Span[] // every stretch of work or waiting, for the run's timeline (rebuilt from step_status on replay)
}
// One stretch of a step: an agent working (run) or the run waiting for you (ask), until it ended (b) and how.
export type Span = { a: number; b: number | null; k: "run" | "ask"; end?: "done" | "failed" | "wait" }
function spansAt(spans: Span[] | undefined, st: StationState, ts: number): Span[] {
  const list = spans ?? [], last = list[list.length - 1], open = last && last.b === null
  if (st === "run" || st === "ask") {
    if (open && last.k === st) return list
    const closed = open ? [...list.slice(0, -1), { ...last, b: ts }] : list
    return [...closed, { a: ts, b: null, k: st }]
  }
  return open ? [...list.slice(0, -1), { ...last, b: ts, end: st === "done" || st === "failed" ? st : "wait" }] : list
}
export type FeedItem = {
  id: number; kind: "tool" | "think" | "ms" | "me" | "reply"; step: string | null; text?: string
  verb?: string; target?: string; meta?: string | null; diff?: [number, number] | null; ok?: boolean; to?: string
  held?: boolean // your message waits until you answer the step's question or permission
}
export type RunUI = {
  run: RunRow; steps: Step[]; pending: Ask[]; feed: FeedItem[]; lastSeq: number; sentBack: number
  reworking: string[] // gates whose send-back is being worked on (until their target finishes)
  iterates?: number // this run is another round of that finished run, with what testing found
  earlier?: Earlier | null
  queuePosition: number
  usage?: UsageRow[] // the run's tokens and cost by model and rate
}

export const BUDGET_RAISE_USD = 5 // engine/steps.py BUDGET_RAISE_USD
export const ENDED: RunStatus[] = ["done", "failed", "stopped"]

const AGENTS: Record<string, string> = { "claude-code": "Claude Code", codex: "Codex", "github-copilot": "GitHub Copilot" }
export const agentName = (id: string | null) => (id && AGENTS[id]) || "The agent"

export const fmtT = (secs: number) => {
  const s = Math.max(0, Math.round(secs)), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60)
  const x = String(s % 60).padStart(2, "0")
  return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`
}
export const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`
export function subagentText(d: Record<string, any>): string {
  if (d.status === "started") return `Started subagent: ${d.name}`
  if (d.status === "waiting") return `Waiting for ${plural(d.count, "subagent")} to finish.`
  return `Subagent ${d.status === "completed" ? "done" : d.status}: ${d.name}`
}
export const usd = (v: number) => "$" + v.toFixed(v > 0 && v < 0.01 ? 4 : 2) // a cheap step is not "$0.00"
export const stepSecs = (s: Step, now: number) => (s.start === null ? 0 : (s.end ?? now) - s.start)

export function fromSnapshot(snap: Snapshot): RunUI {
  return {
    run: { ...snap.run, cost_usd: 0, tokens: 0 },
    steps: snap.steps.map(({ status: _, secs: __, context_report: ___, ...s }) => ({ ...s, status: "wait", cost: 0, tokens: 0, start: null, end: null, shared: null })),
    pending: [], feed: [], lastSeq: 0, sentBack: 0, reworking: [], queuePosition: snap.queue_position, earlier: snap.earlier,
  }
}

const STATION: Record<string, StationState> = { run: "run", ask: "ask", done: "done", failed: "failed", skipped: "done" } // a skipped station is passed; `skipped` says why

// The words the answer bubble says, as in the prototype ("Allowed once: …", "Sent back: …").
const cmdWord = (p: Record<string, any>) => String(p.input?.command ?? p.tool ?? "").trim().split(/\s+/)[0]
function answerText(a: Ask, decision: string, note?: string | null, values?: Record<string, unknown> | null): string {
  const p = a.payload, withNote = (t: string) => t + (note ? `: ${note}` : "")
  switch (`${a.kind}:${decision}`) {
    case "permission:allow_once": return `Allowed once: ${p.input?.command ?? p.tool}`
    case "permission:always": return `Allowed ${cmdWord(p)} for this project`
    case "permission:deny": return `Don't run ${cmdWord(p)}`
    case "folder:allow_once": return `Allowed once: ${p.path}`
    case "folder:always": return `Always allow ${p.path}`
    case "folder:deny": return `Don't allow ${p.path}`
    case "gate:approve": return withNote("Approved")
    case "gate:send_back": return withNote("Sent back")
    case "question:answer": return `Answered: ${Object.values(values ?? {}).join("; ")}`
    case "question:skip": return "Skipped the question"
    case "input:submit": return "Submitted"
    case "check_failed:retry": return "Retry the check"
    case "budget:raise": return `Allowed ${usd(BUDGET_RAISE_USD)} more`
    default: return "Stop the run"
  }
}

export function applyEvent(s: RunUI, e: ServerEvent): RunUI {
  if (e.seq <= s.lastSeq) return s
  const n: RunUI = { ...s, lastSeq: e.seq }
  const d = e.data, step = s.steps.find(x => x.id === e.step_id)
  const label = (st = step) => (st ? `${st.no} ${st.name}` : "")
  const feed = (item: Omit<FeedItem, "id" | "step">) => { n.feed = [...s.feed, { id: e.seq, step: e.step_id, ...item }] }
  const patch = (id: string | null | undefined, f: (x: Step) => Partial<Step>) => {
    n.steps = s.steps.map(x => (x.id === id ? { ...x, ...f(x) } : x))
  }

  switch (e.kind) {
    case "step_status": {
      const st = STATION[d.status] ?? "wait", skipped = d.status === "skipped"
      patch(e.step_id, x => st === "wait" ? { status: st, skipped: false, start: null, end: null, subagents: {}, spans: spansAt(x.spans, st, e.ts) }
        : st === "run" || st === "ask" ? { status: st, start: x.start === null || x.end !== null ? e.ts : x.start, end: null, spans: spansAt(x.spans, st, e.ts) }
        : { status: st, skipped, end: e.ts, subagents: {}, spans: spansAt(x.spans, st, e.ts), ...(d.carried_from ? { carried_from: d.carried_from, carried: d.carried } : {}),
            ...(d.handed_from ? { shared: { kind: "handed", from_name: d.handed_from } } : {}) })
      if (st === "done" || st === "failed")
        n.reworking = s.reworking.filter(g => s.steps.find(x => x.id === g)?.on_send_back !== e.step_id)
      if (step && step.type !== "gate" && !skipped && (st === "done" || st === "failed")) // a skip says why in its own line
        feed({ kind: "ms", text: `${step.name} ${st === "done" ? "finished" : "failed"}`, ok: st === "done" })
      break
    }
    case "ask":
      if (!s.pending.some(a => a.ask_id === d.ask_id))
        n.pending = [...s.pending, { ask_id: d.ask_id, kind: d.kind, step_id: e.step_id!, payload: d.payload ?? {}, at: e.ts }]
      break
    case "answer": {
      const a = s.pending.find(x => x.ask_id === d.ask_id)
      n.pending = s.pending.filter(x => x.ask_id !== d.ask_id)
      if (step?.shared?.ask_id && step.shared.ask_id === d.ask_id) patch(step.id, x => ({ shared: { ...x.shared!, state: "answered", by: d.by ?? null } }))
      if (!a || (e.actor !== "you" && !d.by)) break // expired or ended by the run: the card just goes
      if (a.kind === "budget" && d.decision === "raise")
        n.run = { ...s.run, budget_usd: (a.payload.budget_usd ?? s.run.budget_usd) + BUDGET_RAISE_USD }
      const back = d.decision === "send_back" ? s.steps.find(x => x.id === step?.on_send_back) : undefined
      if (back) { n.sentBack = s.sentBack + 1; n.reworking = [...s.reworking.filter(g => g !== step!.id), step!.id] }
      if (d.by) feed({ kind: "ms", text: `${d.by}: ${answerText(a, d.decision, d.note, d.values)}`, ok: d.decision === "approve" }) // a teammate's review
      else feed({ kind: "me", to: label(back ?? step), text: answerText(a, d.decision, d.note, d.values) })
      break
    }
    case "handoff": { // these steps go to a teammate's computer
      const ids: string[] = d.steps ?? []
      n.steps = s.steps.map(x => (ids.includes(x.id) ? { ...x, shared: { kind: "handoff", to_name: d.to_name, state: "open", head: e.step_id ?? undefined } } : x))
      feed({ kind: "ms", text: `Handed ${ids.map(i => s.steps.find(x => x.id === i)?.name ?? i).join(", ")} to ${d.to_name}. The work is pushed to ${d.branch}.`, ok: true })
      break
    }
    case "handoff_progress":
    case "returned":
      n.steps = s.steps.map(x => (x.shared?.head === e.step_id ? { ...x, shared: { ...x.shared!, state: d.status, progress: d.progress ?? x.shared!.progress } } : x))
      if (e.kind === "returned") feed({ kind: "ms", text: `${d.to_name} ${d.words}${d.note ? `: ${d.note}` : ""}`, ok: d.status === "done" })
      break
    case "review":
      patch(e.step_id, () => ({ shared: { kind: "review", to_name: d.to_name, state: "open", ask_id: d.ask_id } }))
      feed({ kind: "ms", text: `Asked ${d.to_name} to review ${step?.name ?? ""}. You can still answer it yourself.`, ok: true })
      break
    case "handed":
      feed({ kind: "ms", text: `${d.from_name} handed you these steps from run ${d.from_run} on their computer.`, ok: true })
      break
    case "tool":
      feed({ kind: "tool", verb: d.verb, target: d.target, meta: d.meta, diff: d.diff })
      break
    case "thinking": // redacted thinking arrives empty: nothing to show
      if (d.text?.trim()) feed({ kind: "think", text: d.text })
      break
    case "text":
      feed({ kind: "reply", text: d.text })
      break
    case "reply": { // a follow-up's summary repeats its last text; show it once
      const last = [...s.feed].reverse().find(f => f.step === e.step_id)
      if (!(last?.kind === "reply" && last.text === d.text)) feed({ kind: "reply", text: d.text })
      break
    }
    case "output":
      patch(e.step_id, () => ({ output: d.text }))
      break
    case "subagent": {
      if (d.status === "started") patch(e.step_id, x => (x.status === "run" ? { subagents: { ...x.subagents, [d.id]: d.name } } : {}))
      else if (d.status !== "waiting") patch(e.step_id, x => { const { [d.id]: _, ...rest } = x.subagents ?? {}; return { subagents: rest } })
      feed({ kind: "ms", text: subagentText(d), ok: d.status !== "failed" && d.status !== "stopped" })
      break
    }
    case "message":
      feed({ kind: "me", to: d.to ? `${d.to} (via ${label()})` : label(), text: d.text, held: !!d.held })
      break
    case "delivered": // held messages went out once the agent had your answer
      n.feed = s.feed.map(f => (f.held && f.step === e.step_id ? { ...f, held: false } : f))
      break
    case "undelivered":
      n.feed = [...s.feed.map(f => (f.held && f.step === e.step_id ? { ...f, held: false } : f)),
        { id: e.seq, step: e.step_id, kind: "ms", text: d.message, ok: false }]
      break
    case "pickup": // a re-run of a failed or stopped run: its steps continue where that run stopped
      feed({ kind: "ms", text: d.note, ok: true })
      break
    case "iterate":
      n.iterates = d.from
      feed({ kind: "me", to: "every step that runs again", text: d.note })
      break
    case "error":
    case "limit": // a plan limit paused the run; the message says when it carries on
      feed({ kind: "ms", text: d.message, ok: false })
      break
    case "live": { // swap the step's last estimate for this one, in the step and in the run
      const was = s.steps.find(x => x.id === e.step_id)?.live ?? { usd: 0, tokens: 0 }
      n.run = { ...s.run, cost_usd: s.run.cost_usd + d.usd - was.usd, tokens: s.run.tokens + d.tokens - was.tokens }
      patch(e.step_id, x => ({ cost: x.cost + d.usd - was.usd, tokens: x.tokens + d.tokens - was.tokens, live: { usd: d.usd, tokens: d.tokens } }))
      break
    }
    case "usage": { // the real figures replace the estimate
      const was = s.steps.find(x => x.id === e.step_id)?.live ?? { usd: 0, tokens: 0 }
      n.run = { ...s.run, cost_usd: s.run.cost_usd + d.usd - was.usd, tokens: s.run.tokens + d.tokens - was.tokens }
      n.usage = addRows(s.usage ?? [], d.models ?? [])
      patch(e.step_id, x => ({ cost: x.cost + d.usd - was.usd, tokens: x.tokens + d.tokens - was.tokens, live: undefined,
        usage: addRows(x.usage ?? [], d.models ?? []),
        ...(d.context ? { context_report: mergeContext(x.context_report, d.context) } : {}) }))
      break
    }
    case "run_status": {
      const ended = ENDED.includes(d.status)
      n.run = { ...s.run, status: d.status, ended_at: ended ? e.ts : null }
      if (ended) n.reworking = []
      // interrupted steps go back to waiting with no clock, so a resumed run times them afresh
      if (ended) n.steps = s.steps.map(x => (x.status === "run" || x.status === "ask" ? { ...x, status: "wait", start: null, end: null, subagents: {}, spans: spansAt(x.spans, "wait", e.ts) } : x))
      if (d.status !== "queued") n.queuePosition = 0
      break
    }
  }
  return n
}
