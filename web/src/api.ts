import type { AgentInfo } from "./editor/Inspector"
import type { AgentName, PipelineJson } from "./editor/model"
import type { FieldJson, Values } from "./fields/Fields"
import type { AskKind, RunStatus } from "./run/reducer"
// The per-launch token arrives once as ?t= on the page URL. Keep it in sessionStorage and take it off the URL.
const KEY = "workbench.token"

export type Project = { key: string; path: string; name: string; line_index: number }

export function initToken(loc: Location = window.location): void {
  const url = new URL(loc.href)
  const t = url.searchParams.get("t")
  if (!t) return
  sessionStorage.setItem(KEY, t)
  url.searchParams.delete("t")
  history.replaceState(history.state, "", url.pathname + url.search + url.hash)
}

export const token = (): string => sessionStorage.getItem(KEY) ?? ""

// A failed /api call: the server's {error, line} plus the whole parsed body (a 422 on GET also carries `yaml`).
export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly line: number | null, readonly body: any) { super(message) }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set("X-Workbench-Token", token())
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json")
  const res = await fetch(path, { ...init, headers })
  if (!res.ok) {
    const text = await res.text()
    let body: any = null
    try { body = JSON.parse(text) } catch { /* not JSON */ }
    const msg = (typeof body?.error === "string" ? body.error : null) ?? text
    throw new ApiError(msg || `${init.method ?? "GET"} ${path}: ${res.status}`, res.status, body?.line ?? null, body)
  }
  return res.json() as Promise<T>
}

export const getProjects = () => api<Project[]>("/api/projects")
export const openProject = (path: string) => api<Project>("/api/projects", { method: "POST", body: JSON.stringify({ path }) })
// The folder dialog of the machine Workbench runs on; null when cancelled.
export const pickFolder = () => api<{ path: string | null }>("/api/pick-folder", { method: "POST" }).then(r => r.path)

// The file dialog of the machine Workbench runs on; [] when cancelled.
export const pickFiles = () => api<{ paths: string[] }>("/api/pick-files", { method: "POST" }).then(r => r.paths)

export type PipelineInfo = { file: string; name: string; default: boolean; agent: string; steps: unknown[]; inputs: FieldJson[] }
export type PipelineError = { file: string; line: number | null; message: string }
export const getPipelines = (key: string) =>
  api<{ pipelines: PipelineInfo[]; errors: PipelineError[] }>(`/api/projects/${encodeURIComponent(key)}/pipelines`)
// Uncommitted files when a run takes a new branch in the project folder ("ask": refused while there are any).
export type Changes = "ask" | "bring" | "stash" | "commit"
export type Placed = {
  mode: "branch" | "worktree" | null; branch: string | null; reason: string | null
  question: string | null; options: string[]; current: string; dirty: string[]; cost_usd: number
}
export const placeRun = (key: string, query: string, agent: string) =>
  api<Placed>(`/api/projects/${encodeURIComponent(key)}/placement`, { method: "POST", body: JSON.stringify({ query, agent }) })
export const startRun = (key: string, body: { pipeline_file: string; title: string; branch: string | null; inputs: Values; budget_usd?: number; switch?: Changes }) =>
  api<{ run_id: number; queue_position: number }>(`/api/projects/${encodeURIComponent(key)}/runs`, { method: "POST", body: JSON.stringify(body) })

const pk = (key: string) => `/api/projects/${encodeURIComponent(key)}`
export type PipelineFile = { file: string; yaml: string; etag: string; pipeline: PipelineJson }
export const getPipelineFile = (key: string, path: string) =>
  api<PipelineFile>(`${pk(key)}/pipelines/file?path=${encodeURIComponent(path)}`)
export const getPromptFile = (key: string, pipeline: string, path: string) =>
  api<{ text: string }>(`${pk(key)}/pipelines/prompt-file?pipeline=${encodeURIComponent(pipeline)}&path=${encodeURIComponent(path)}`)
    .then((r) => r.text)
export const savePipeline = (key: string, body: { file: string | null; yaml: string; etag: string | null }) =>
  api<{ file: string; etag: string }>(`${pk(key)}/pipelines`, { method: "PUT", body: JSON.stringify(body) })
export const getAgents = () => api<AgentInfo[]>("/api/agents")
// What this person's agent offers. models is empty (and error says why) when the agent couldn't be asked.
// This computer's machines (server: workbench.machines).
export type Machine = { name: string; host: string; folder: string }
export type MachineTest = { ok: boolean; system: string; folder: string; error: string }
const mk = (name: string) => `/api/machines/${encodeURIComponent(name)}`
export const getMachines = () => api<Machine[]>("/api/machines")
export const putMachine = (name: string, host: string, folder: string) =>
  api<Machine[]>(mk(name), { method: "PUT", body: JSON.stringify({ host, folder }) })
export const deleteMachine = (name: string) => api<Machine[]>(mk(name), { method: "DELETE" })
export const testMachine = (name: string) => api<MachineTest>(`${mk(name)}/test`, { method: "POST" })
export type ModelInfo = { id: string; name: string; description: string; efforts: string[]; default: boolean }
export type ModelList = { models: ModelInfo[]; error: string }
export const getAgentModels = (name: string) => api<ModelList>(`/api/agents/${encodeURIComponent(name)}/models`)

// History, audit, home and settings (the server's runner.summary, audit_lines and /api/home).
export type RunSummary = {
  id: number; title: string; pipeline_file: string; branch: string | null; status: RunStatus
  started_at: number; ended_at: number | null; cost_usd: number; mini: string
  ask: { ask_id: string; kind: AskKind; step_id: string; no: string | null; name: string | null; tool: string | null; write?: boolean | null } | null
  running: { no: string; name: string }[]
  resume_from: { id: string; no: string; name: string } | null
}
export type AuditLine = { ts: number; cls: "sys" | "you" | "agent" | "bad"; who: string; text: string; note: string | null; project?: string | null }
export type HomeJson = {
  lines: { key: string; name: string; path: string; line_index: number; git: boolean; agent: AgentName
    pipelines: { file: string; name: string; default: boolean; agent: string; agents?: string[] }[]; run: RunSummary | null }[]
  recent: AuditLine[]
}
export type Settings = { transcript_days: number }
export const getProjectRuns = (key: string) =>
  api<{ runs: RunSummary[]; storage_bytes: number; transcript_days: number }>(`${pk(key)}/runs`)
export const getAudit = (runId: number) => api<AuditLine[]>(`/api/runs/${runId}/audit`)
export const getHome = () => api<HomeJson>("/api/home")
export const getSettings = () => api<Settings>("/api/settings")
export const putSettings = (body: Settings) => api<Settings>("/api/settings", { method: "PUT", body: JSON.stringify(body) })
export const resumeFrom = (runId: number) => api<unknown>(`/api/runs/${runId}/resume-from`, { method: "POST" })
// note: an iteration — what testing the finished run found; the steps that run again continue their sessions
export const rerunFrom = (runId: number, stepId: string, note?: string) =>
  api<{ run_id: number; queue_position: number }>(`/api/runs/${runId}/rerun`, { method: "POST", body: JSON.stringify({ from_step: stepId, note }) })
export const runAgain = (runId: number) => api<{ run_id: number; queue_position: number }>(`/api/runs/${runId}/again`, { method: "POST" })

// Project settings (D12, D13): the default agent and linked folders, saved on this machine.
export type Access = "ask" | "read" | "rw" | "never"
export type LinkedFolder = { path: string; shown: string; name: string; access: Access; source: string; quote: string | null }
export type ProjectSettings = { agent: AgentName; budget_usd: number; linked: LinkedFolder[] }
export const getProjectSettings = (key: string) => api<ProjectSettings>(`${pk(key)}/settings`)
export const setProjectAgent = (key: string, agent: AgentName) =>
  api<{ agent: AgentName }>(`${pk(key)}/agent`, { method: "PUT", body: JSON.stringify({ agent }) })
export const setProjectBudget = (key: string, budget_usd: number) =>
  api<{ budget_usd: number }>(`${pk(key)}/budget`, { method: "PUT", body: JSON.stringify({ budget_usd }) })
export const setLinkedFolder = (key: string, path: string, access: Access) =>
  api<LinkedFolder>(`${pk(key)}/linked`, { method: "PUT", body: JSON.stringify({ path, access }) })

// One record of a step's stored transcript: the agent's own events plus the prompt it was given.
export type TranscriptRec = { ts: number; kind: string; text?: string; id?: string; name?: string; verb?: string; target?: string
  input?: Record<string, unknown>; tool_use_id?: string; is_error?: boolean; steer?: boolean; agent?: string; status?: string; model?: string; to?: string
  run?: string; exit?: number; output?: string; machine?: string } // a check's record
export const getDiff = (runId: number, path: string) => api<{ path: string; diff: string }>(`/api/runs/${runId}/diff?path=${encodeURIComponent(path)}`)
export const getTranscript = (runId: number, step: string, after = 0) =>
  api<TranscriptRec[]>(`/api/runs/${runId}/steps/${encodeURIComponent(step)}/transcript?after=${after}`)

// Push alerts: this computer's webhooks for a project (server: workbench.alerts).
export type HookKind = "slack" | "gchat" | "generic"
export type Hook = { name: string; kind: HookKind; url: string; events: string[] }
export type HooksJson = { hooks: Hook[]; events: string[]; default_events: string[] }
export const getHooks = (key: string) => api<HooksJson>(`${pk(key)}/alerts`)
export const putHooks = (key: string, hooks: Hook[]) => api<HooksJson>(`${pk(key)}/alerts`, { method: "PUT", body: JSON.stringify({ hooks }) })
export const testHook = (key: string, name: string) =>
  api<{ ok: boolean; error: string }>(`${pk(key)}/alerts/test`, { method: "POST", body: JSON.stringify({ name }) })

// The run report: markdown from the project's report.md (template: its path) or the built-in one (template: null).
export const getReport = (runId: number) => api<{ markdown: string; template: string | null }>(`/api/runs/${runId}/report`)

// Shared: one database per project for reviews and hand-offs (server: workbench.shared, workbench.handoff).
export type Member = { email: string; name: string | null; seen_at?: number }
export type SharedJson = { url: string; set: boolean; me: { email: string; name: string } | null; repo: string | null; members: Member[]; error: string }
export const getShared = (key: string) => api<SharedJson>(`${pk(key)}/shared`)
export const putShared = (key: string, url: string) => api<SharedJson>(`${pk(key)}/shared`, { method: "PUT", body: JSON.stringify({ url }) })
export type TeamRequest = {
  id: string; kind: "review" | "handoff"; status: string; from_email: string; from_name: string; to_email: string
  title: string; step_id: string; steps: string[]; branch: string | null; pipeline_file: string | null; run: number | null
  note: string | null; report: string; created_at: number; project: string; project_name: string; can_send_back: boolean
  reply: { run?: number; progress?: { done: number; total: number }; note?: string; error?: string }
}
export const getInbox = () => api<{ requests: TeamRequest[] }>("/api/shared/inbox").then(r => r.requests)
const rq = (id: string, what: string) => `/api/shared/requests/${encodeURIComponent(id)}/${what}`
export const decideReview = (id: string, project: string, decision: "approve" | "send_back", note: string) =>
  api<{ ok: boolean }>(rq(id, "decide"), { method: "POST", body: JSON.stringify({ project, decision, note }) })
export const declineHandoff = (id: string, project: string, note: string) =>
  api<{ ok: boolean }>(rq(id, "decline"), { method: "POST", body: JSON.stringify({ project, note }) })
export const acceptHandoff = (id: string, project: string) =>
  api<{ run_id: number }>(rq(id, "accept"), { method: "POST", body: JSON.stringify({ project }) })
