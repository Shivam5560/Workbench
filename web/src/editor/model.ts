// Pure editor model for the pipeline editor. Every function returns a new model.
import type { FieldJson } from "../fields/Fields"
import { KIND_SUB, type StationIn } from "../lineMap/layout"

export type Kind = "agent" | "gate" | "check" | "action" | "input"
export type AgentName = "claude-code" | "codex" | "github-copilot"
export type EdNode = {
  key: string // client-side identity, never written
  id: string | null // the loaded step id, kept so run history and resume still match; null for new nodes
  name: string
  kind: Kind
  agent: AgentName | null
  model: string | null // agent and action steps only; null = the agent's own setting
  effort?: Effort | null // agent and action steps only; null = the agent's own setting
  context?: Context | null // agent and action steps only; null = the pipeline's
  session?: "fresh" | "continue" | "handoff" | null // continue the last same-agent session, or start fresh with its summary
  machine?: string | null // checks only: a machine set up on this computer; null = here
  prompt: string
  promptFile?: string | null // agent and action steps: instructions kept in this file (relative to the pipeline's folder)
  run: string
  back: string | null // a node key: a gate's send-back target, or a check's on-fail target
  tries?: number | null // a check with an on-fail target: runs before it stops and asks; null = 3
  par: boolean
  linkedFolders: string[]
  fields: FieldJson[]
  stage: string | null // groups stations into a labelled band on the run graph
  assign?: string | null // a teammate's git email: a gate they review, or steps they do on their computer
  when?: string | null // shell command; a non-zero exit skips the station
  whenAsk?: string | null // a yes/no question a small agent answers; NO skips the station
}
export type Context = "full" | "project" | "lean"
export type Effort = "none" | "minimal" | "low" | "medium" | "high" | "xhigh" | "max" | "ultra"
export type EdModel = { name: string; isDefault: boolean; agent: AgentName; context?: Context; inputs: FieldJson[]; nodes: EdNode[] }

export type StepJson = {
  id: string; name: string; type: Kind; agent: AgentName | null; model?: string | null; effort?: Effort | null; prompt: string | null
  context?: Context | null; session?: "fresh" | "continue" | "handoff" | null; machine?: string | null
  run: string | null; on_send_back: string | null; linked_folders: string[]; fields?: FieldJson[]; stage?: string | null
  prompt_file?: string | null; on_fail?: string | null; max_attempts?: number | null; assign?: string | null; when?: string | null; when_ask?: string | null
}
export type PipelineJson = { name: string; default: boolean; agent: AgentName; context?: Context; inputs?: FieldJson[]; steps: (StepJson | { parallel: StepJson[] })[] }

export const AGENT_LABEL: Record<AgentName, string> = { "claude-code": "Claude Code", codex: "Codex", "github-copilot": "GitHub Copilot" }
const DEFAULT_NAME: Record<Kind, string> = { agent: "New agent step", gate: "New gate", check: "New check", action: "New action", input: "New input" }

const newNode = (key: string, kind: Kind, back: string | null): EdNode => ({
  key, id: null, name: DEFAULT_NAME[kind], kind, agent: null, model: null, effort: null, prompt: "", promptFile: null, run: kind === "check" ? "npm test" : "", back, tries: null, par: false, linkedFolders: [], fields: [], stage: null, context: null, session: null, machine: null, assign: null,
})
const nextKey = (m: EdModel) => "n" + (Math.max(0, ...m.nodes.map((n) => +n.key.slice(1))) + 1)

export function fromPipeline(p: PipelineJson): EdModel {
  const idKey: Record<string, string> = {}
  const flat: { s: StepJson; par: boolean }[] = []
  for (const e of p.steps) {
    if ("parallel" in e) e.parallel.forEach((s, i) => flat.push({ s, par: i > 0 }))
    else flat.push({ s: e, par: false })
  }
  flat.forEach(({ s }, i) => (idKey[s.id] = "n" + (i + 1)))
  return {
    name: p.name, isDefault: p.default, agent: p.agent, context: p.context ?? "full", inputs: p.inputs ?? [],
    nodes: flat.map(({ s, par }, i) => ({
      key: "n" + (i + 1), id: s.id, name: s.name, kind: s.type, agent: s.agent, model: s.model ?? null, effort: s.effort ?? null, prompt: s.prompt ?? "", run: s.run ?? "",
      back: (s.on_send_back ?? s.on_fail) ? idKey[(s.on_send_back ?? s.on_fail)!] ?? null : null, par,
      promptFile: s.prompt_file ?? null, tries: s.max_attempts ?? null, linkedFolders: s.linked_folders ?? [], fields: s.fields ?? [], stage: s.stage ?? null,
      context: s.context ?? null, session: s.session ?? null, machine: s.machine ?? null, assign: s.assign ?? null, when: s.when ?? null, whenAsk: s.when_ask ?? null,
    })),
  }
}

export const blankModel = (agent: AgentName = "claude-code"): EdModel => ({ name: "New pipeline", isDefault: false, agent, inputs: [], nodes: [newNode("n1", "agent", null)] })

// A parallel node joins the single station before it, unless either is a gate or an input (prototype stages()).
export function stages(m: EdModel): EdNode[][] {
  const out: EdNode[][] = []
  m.nodes.forEach((n, i) => {
    const last = out[out.length - 1]
    if (n.par && n.kind !== "gate" && n.kind !== "input" && i > 0 && last.length === 1 && last[0].kind !== "gate" && last[0].kind !== "input") last.push(n)
    else out.push([n])
  })
  return out
}

// Loaded nodes keep their id. New ones get the prototype's yid(): slug of the name, "step" when empty,
// -2/-3 on duplicates in station order, never reusing a kept id.
export function stepIds(m: EdModel): Record<string, string> {
  const used = new Set<string>(m.nodes.flatMap((n) => (n.id ? [n.id] : []))), ids: Record<string, string> = {}
  for (const n of m.nodes) {
    if (n.id) { ids[n.key] = n.id; continue }
    const base = n.name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "step"
    let id = base
    for (let i = 2; used.has(id); i++) id = `${base}-${i}`
    used.add(id)
    ids[n.key] = id
  }
  return ids
}

export function toStations(m: EdModel): StationIn[] {
  const ids = stepIds(m), group = new Map<string, number>()
  stages(m).forEach((g, i) => g.length === 2 && g.forEach((n) => group.set(n.key, i)))
  return m.nodes.map((n, i) => ({
    id: ids[n.key], no: String(i + 1).padStart(2, "0"), name: n.name, type: n.kind,
    parallelGroup: group.get(n.key) ?? null, backTo: n.back ? ids[n.back] ?? null : null, state: "wait", stage: n.stage,
    sub: n.assign ? `For ${n.assign.split("@")[0]}` : n.when || n.whenAsk != null ? "If needed" : n.kind === "agent" ? AGENT_LABEL[n.agent ?? m.agent] : KIND_SUB[n.kind],
  }))
}

const talks = (n: EdNode) => n.kind === "agent" || n.kind === "action"
const runsOn = (m: EdModel, n: EdNode): AgentName => (n.kind === "agent" ? n.agent ?? m.agent : m.agent)

// The station whose session `session: continue` would carry on: the nearest earlier one run by the same agent.
export function continuesFrom(m: EdModel, key: string): EdNode | null {
  const i = m.nodes.findIndex((n) => n.key === key)
  if (i < 0 || !talks(m.nodes[i])) return null
  const agent = runsOn(m, m.nodes[i])
  return m.nodes.slice(0, i).reverse().find((n) => talks(n) && runsOn(m, n) === agent) ?? null
}

// A new agent or action station continues the earlier session by default (its context is already cached).
const withSession = (m: EdModel, key: string): EdModel =>
  continuesFrom(m, key) ? updateNode(m, key, { session: "continue" }) : m

export function insertAfter(m: EdModel, key: string | null, kind: Kind): { model: EdModel; key: string } {
  let at = key === null ? m.nodes.length - 1 : m.nodes.findIndex((n) => n.key === key)
  // after the first of a pair means after the pair, so the new node doesn't take the partner
  const pair = stages(m).find((g) => g.length === 2 && g[0].key === key)
  if (pair) at++
  const nk = nextKey(m)
  const n = newNode(nk, kind, kind === "gate" ? m.nodes[at]?.key ?? null : null)
  const nodes = [...m.nodes]
  nodes.splice(at + 1, 0, n)
  return { model: withSession({ ...m, nodes }, nk), key: nk }
}

export function removeNode(m: EdModel, key: string): { model: EdModel; select: string | null } {
  const i = m.nodes.findIndex((n) => n.key === key)
  if (i < 0) return { model: m, select: null }
  const nodes = m.nodes.filter((n) => n.key !== key).map((n) => (n.back === key ? { ...n, back: null } : n))
  // the partner of a removed first-of-pair would otherwise attach to the station before the pair
  if (m.nodes[i + 1]?.par && !m.nodes[i].par) nodes[i] = { ...nodes[i], par: false }
  return { model: { ...m, nodes }, select: (nodes[i] ?? nodes[i - 1])?.key ?? null }
}

export function setKind(m: EdModel, key: string, kind: Kind): EdModel {
  const i = m.nodes.findIndex((n) => n.key === key)
  const nodes = m.nodes.map((n, j) => {
    if (n.key === key) {
      const x = { ...n, kind }
      if (kind === "gate") { x.par = false; x.back ??= m.nodes[i - 1]?.key ?? null } else x.back = null
      if (kind === "input") { x.par = false; if (!x.fields.length) x.fields = [newField(m)] }
      if (kind === "check" && !x.run) x.run = "npm test"
      if (kind !== "check") x.machine = null
      return x
    }
    // a gate can't lead a pair, so its partner runs on its own
    return (kind === "gate" || kind === "input") && j === i + 1 && n.par ? { ...n, par: false } : n
  })
  const was = m.nodes[i]
  const next = { ...m, nodes }
  if (kind !== "agent" && kind !== "action") return updateNode(next, key, { session: null, context: null })
  return was && !talks(was) ? withSession(next, key) : next
}

// Every field id in the pipeline (run inputs and input steps), minus the given list (the one being edited).
export const fieldIds = (m: EdModel, except?: FieldJson[]): Set<string> =>
  new Set([m.inputs, ...m.nodes.map((n) => n.fields)].filter((l) => l !== except).flatMap((l) => l.map((f) => f.id)))

export function newField(m: EdModel): FieldJson {
  const used = fieldIds(m)
  let id = "field"
  for (let i = 2; used.has(id); i++) id = `field-${i}`
  return { id, label: "New field", kind: "text", required: false, help: null, default: null, options: [] }
}

export const updateNode = (m: EdModel, key: string, patch: Partial<EdNode>): EdModel =>
  ({ ...m, nodes: m.nodes.map((n) => (n.key === key ? { ...n, ...patch } : n)) })

// Used only in tests: the server's pipeline JSON shape.
export function toPipelineJson(m: EdModel): PipelineJson {
  const ids = stepIds(m)
  const step = (n: EdNode): StepJson => ({
    id: ids[n.key], name: n.name, type: n.kind, agent: n.kind === "agent" ? n.agent : null,
    model: n.kind === "agent" || n.kind === "action" ? n.model : null,
    effort: n.kind === "agent" || n.kind === "action" ? n.effort ?? null : null,
    prompt: talks(n) && !n.promptFile ? n.prompt : null, run: n.kind === "check" ? n.run : null,
    on_send_back: n.kind === "gate" && n.back ? ids[n.back] ?? null : null, linked_folders: n.linkedFolders,
    ...(talks(n) && n.promptFile ? { prompt_file: n.promptFile } : {}),
    ...(n.kind === "check" && n.back ? { on_fail: ids[n.back] ?? null, ...(n.tries && n.tries !== 3 ? { max_attempts: n.tries } : {}) } : {}),
    fields: n.kind === "input" ? n.fields : [], stage: n.stage,
    ...(n.kind === "check" && n.machine ? { machine: n.machine } : {}),
    ...(talks(n) && n.context ? { context: n.context } : {}), ...(talks(n) && n.session ? { session: n.session } : {}),
    ...(n.assign ? { assign: n.assign } : {}),
    ...(talks(n) && n.when ? { when: n.when } : {}),
    ...(talks(n) && n.whenAsk ? { when_ask: n.whenAsk } : {}),
  })
  return {
    name: m.name, default: m.isDefault, agent: m.agent, inputs: m.inputs,
    ...(m.context && m.context !== "full" ? { context: m.context } : {}),
    steps: stages(m).map((g) => (g.length === 2 ? { parallel: g.map(step) } : step(g[0]))),
  }
}
