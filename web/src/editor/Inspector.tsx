// The station inspector: the prototype's drawInsp(), driven by the pure editor model.
import { useEffect, useState } from "react"
import { SlashText } from "../run/Slash"
import { getAgentModels, getMachines, type Machine, type ModelList } from "../api"
import { FieldsEditor } from "./FieldsEditor"
import { AGENT_LABEL, continuesFrom, fieldIds, removeNode, setKind, stages, updateNode,
  type AgentName, type Context, type EdModel, type EdNode, type Effort, type Kind } from "./model"
import "./editor.css"

export const CONTEXT_LABEL: Record<Context, string> = { full: "Full", project: "Project", lean: "Lean" }
const CONTEXT_HELP: Record<Context, string> = {
  full: "Everything you have set up: personal plugins, skills and MCP servers too.",
  project: "The project's instructions, settings and MCP servers. Nothing personal, apart from your permissions and sign-in.",
  lean: "Project instructions and basic file and shell tools. No skills or MCP servers. Cheapest to start.",
}
// what a level means differs by agent: only Claude Code has all three
const AGENT_CONTEXT_NOTE: Partial<Record<AgentName, string>> = {
  codex: "Codex loads the same setup at every level.",
  "github-copilot": "For Copilot only Lean differs: fewer tools, no built-in MCP servers, no shell.",
}

function SessionFields({ model, node, onChange }: { model: EdModel; node: EdNode; onChange: (patch: Partial<EdNode>) => void }) {
  const agent = node.kind === "agent" ? node.agent ?? model.agent : model.agent
  const paired = stages(model).some((g) => g.length === 2 && g.includes(node))
  const from = continuesFrom(model, node.key)
  const on = node.session === "continue" && !paired
  const handed = node.session === "handoff"
  const level = node.context ?? model.context ?? "full"
  // a prompt cache belongs to one model, so a different one pays to read the whole history again
  const switches = on && from && (from.model ?? "") !== (node.model ?? "")
  return <>
    <div className="fld"><label htmlFor="f-session">Session</label>
      <select id="f-session" value={on ? "continue" : handed ? "handoff" : "fresh"}
        onChange={(e) => onChange({ session: e.target.value === "fresh" ? null : e.target.value as "continue" | "handoff" })}>
        <option value="fresh">Start fresh</option>
        <option value="handoff">Start fresh with a hand-off</option>
        <option value="continue" disabled={paired}>Continue the earlier session</option>
      </select>
      <span className="lb">{handed ? "Gets only the earlier station's summary, which that station writes at the end of its reply."
        : paired ? "Stations that run side by side each start fresh."
        : switches ? `${from.name} runs on another model, so this one reads that whole history again. A hand-off is usually cheaper.`
        : !on ? "Sees only its instructions and the files: right for an independent review."
        : from ? `Carries on from ${from.name}, with what it already read and did. Cheaper to start.`
        : `No earlier ${AGENT_LABEL[agent]} station, so it starts fresh.`}</span></div>
    <div className="fld"><label htmlFor="f-context">Context</label>
      <select id="f-context" value={node.context ?? ""} onChange={(e) => onChange({ context: (e.target.value || null) as Context | null })}>
        <option value="">Pipeline's setting ({CONTEXT_LABEL[model.context ?? "full"]})</option>
        {(Object.keys(CONTEXT_LABEL) as Context[]).map((c) => <option key={c} value={c}>{CONTEXT_LABEL[c]}</option>)}
      </select>
      <span className="lb">{AGENT_CONTEXT_NOTE[agent] ?? CONTEXT_HELP[level]}</span></div>
  </>
}

// Where a check station runs: this computer, or one of its machines (set up in Project settings).
function RunsOn({ machine, onChange }: { machine: string | null; onChange: (m: string | null) => void }) {
  const [list, setList] = useState<Machine[] | null>(null)
  useEffect(() => { getMachines().then((l) => setList(Array.isArray(l) ? l : []), () => setList([])) }, [])
  const known = list?.find((m) => m.name === machine)
  return (
    <div className="fld"><label htmlFor="f-machine">Runs on</label>
      <select id="f-machine" value={machine ?? ""} onChange={(e) => onChange(e.target.value || null)}>
        <option value="">This computer</option>
        {list?.map((m) => <option key={m.name} value={m.name}>{m.name}</option>)}
        {machine && !known && <option value={machine}>{machine}{list ? " (not set up here)" : ""}</option>}
      </select>
      <span className="lb">{known ? `The run's files are copied to ${known.host}, and the command runs there.`
        : machine && list ? "Add this machine in Project settings, or runs of this pipeline are refused."
        : list && !list.length ? "To verify on another machine, add one in Project settings." : "Where the command runs."}</span></div>
  )
}

export type AgentInfo = { name: string; label: string; available: boolean; reason: string }
export type Member = { email: string; name: string | null }
const EMAIL = /^[^\s@]+@[^\s@]+$/

// Who does this station: you (empty), or a teammate by their git email. Steps in a row with the same person are
// handed to them together; a gate assigned to them is a review they answer.
function Assign({ model, node, members, onChange }: { model: EdModel; node: EdNode; members: Member[]; onChange: (m: EdModel) => void }) {
  const v = node.assign ?? ""
  const bad = !!v && !EMAIL.test(v)
  const stageNodes = node.stage ? model.nodes.filter((o) => o.stage === node.stage) : []
  const mixed = stageNodes.length > 1 && stageNodes.some((o) => (o.assign ?? "") !== v)
  const setAll = () => onChange({ ...model, nodes: model.nodes.map((o) => (o.stage === node.stage ? { ...o, assign: node.assign ?? null } : o)) })
  const who = members.find((m) => m.email.toLowerCase() === v.toLowerCase())
  return (
    <div className="fld"><label htmlFor="f-assign">Assigned to</label>
      <input id="f-assign" className="mono" value={v} list="f-assign-list" placeholder="You (leave empty), or a teammate's git email"
        aria-invalid={bad} onChange={(e) => onChange(updateNode(model, node.key, { assign: e.target.value.trim() ? e.target.value.trim() : null }))} />
      <datalist id="f-assign-list">{members.map((m) => <option key={m.email} value={m.email}>{m.name ?? m.email}</option>)}</datalist>
      <span className="lb" role={bad ? "alert" : undefined}>{bad ? "Use the teammate's git email, e.g. ana@company.com."
        : !v ? "Runs on your computer."
        : node.kind === "gate" ? `${who?.name ?? v} reviews this from their Workbench. You can still answer it yourself.`
        : `${who?.name ?? v} does this on their computer, from the outputs so far. Needs a shared database in Project settings; without one it runs here.`}</span>
      {mixed && <button type="button" className="danger" onClick={setAll}>Assign all of stage {node.stage} {v ? "to the same person" : "to you"}</button>}
    </div>
  )
}
type Props = {
  model: EdModel
  selectedKey: string | null
  agents: AgentInfo[]
  linked?: string[] // linked folder names for this project
  project?: string // the project key: the `/` list in the instructions box
  members?: Member[] // teammates seen in the project's shared database
  onChange: (m: EdModel) => void
  onSelect: (key: string | null) => void
  readPromptFile?: (path: string) => Promise<string> // a prompt_file's text, relative to the pipeline's folder
}

const EFFORT_LABEL: Record<Effort, string> = { none: "None", minimal: "Minimal", low: "Low", medium: "Medium", high: "High",
  xhigh: "Extra high", max: "Max", ultra: "Ultra" }
// offered when the agent couldn't say what its models take
const ANY_EFFORT: Effort[] = ["low", "medium", "high", "xhigh", "max"]

// The last list each agent gave: shown at once on the next station, while it is asked again.
const lastModels = new Map<string, ModelList>()

// The agent's own model list, asked for when a step that uses it is shown. null while asking the first time.
function useModels(agent: AgentName | null): ModelList | null {
  const [got, setGot] = useState<{ agent: string; list: ModelList } | null>(null)
  useEffect(() => {
    if (!agent) return
    let live = true
    getAgentModels(agent).then((list) => {
      if (list.models?.length) lastModels.set(agent, list)
      if (live) setGot({ agent, list })
    },
      (e) => { if (live) setGot({ agent, list: { models: [], error: String(e.message ?? e) } }) })
    return () => { live = false }
  }, [agent])
  return got && got.agent === agent ? got.list : (agent && lastModels.get(agent)) || null
}

function ModelFields({ agent, model, effort, onChange }: {
  agent: AgentName; model: string | null; effort: Effort | null; onChange: (patch: { model?: string | null; effort?: Effort | null }) => void
}) {
  const list = useModels(agent)
  const models = list?.models ?? []
  const find = (id: string | null) => (id ? models.find((m) => m.id === id) : models.find((m) => m.default))
  const chosen = find(model)
  // an unlisted model (typed in the YAML) may take anything; no model means whatever the default one takes
  const efforts: string[] = !models.length || (model && !chosen) ? ANY_EFFORT : chosen?.efforts ?? []
  const pick = (id: string | null) => {
    const next = find(id)
    onChange(effort && next && !next.efforts.includes(effort) ? { model: id, effort: null } : { model: id })
  }
  return <>
    <div className="fld"><label htmlFor="f-model">Model</label>
      {list && !models.length
        ? <input id="f-model" value={model ?? ""} placeholder="Default (the agent's own setting), or a model name"
            onChange={(e) => onChange({ model: e.target.value.trim() || null })} />
        : <select id="f-model" value={model ?? ""} onChange={(e) => pick(e.target.value || null)}>
            <option value="">{list ? `Default (${AGENT_LABEL[agent]}'s own setting)` : "Loading your models…"}</option>
            {models.filter((m) => m.id).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            {model && !models.some((m) => m.id === model) && <option value={model}>{model}{list ? " (not in your list)" : ""}</option>}
          </select>}
      {list?.error ? <span className="lb">Couldn't list {AGENT_LABEL[agent]}'s models ({list.error}). Type a name.</span>
        : chosen?.description && <span className="lb">{chosen.description}</span>}</div>
    <div className="fld"><label htmlFor="f-effort">Effort</label>
      <select id="f-effort" value={effort ?? ""} disabled={!efforts.length && !effort}
        onChange={(e) => onChange({ effort: (e.target.value || null) as Effort | null })}>
        <option value="">{efforts.length || !list ? "Default (the agent's own setting)" : model ? "This model has no effort setting" : "Pick a model to set effort"}</option>
        {efforts.map((v) => <option key={v} value={v}>{EFFORT_LABEL[v as Effort] ?? v}</option>)}
        {effort && !efforts.includes(effort) && <option value={effort}>{EFFORT_LABEL[effort]}{list ? " (not offered for this model)" : ""}</option>}
      </select></div>
  </>
}
const KINDS: [Kind, string][] = [["agent", "Agent"], ["gate", "Gate"], ["check", "Check"], ["action", "Action"], ["input", "Input"]]
const KIND_LABEL: Record<Kind, string> = { agent: "Agent step", gate: "Gate", check: "Check", action: "Action", input: "Input" }
const no = (i: number) => String(i + 1).padStart(2, "0")

// Instructions kept in their own file: shown, not edited here.
function PromptFile({ path, read }: { path: string; read?: (path: string) => Promise<string> }) {
  const [text, setText] = useState("")
  useEffect(() => {
    let live = true
    setText("")
    read?.(path).then((t) => live && setText(t), (e: Error) => live && setText(`Can't read ${path}: ${e.message}`))
    return () => { live = false }
  }, [path, read])
  return (
    <div className="fld"><label htmlFor="f-prompt">Instructions from {path}</label>
      <textarea id="f-prompt" readOnly value={text} />
      <span className="lb">Edit this file to change the instructions.</span></div>
  )
}

export function Inspector({ model, selectedKey, agents, linked = [], members = [], onChange, onSelect, readPromptFile, project }: Props) {
  const i = model.nodes.findIndex((n) => n.key === selectedKey)
  if (i < 0) return (
    <section className="panel insp" aria-label="Station inspector">
      <div className="phead"><h3>Station</h3></div>
      <div className="emptyi">Select a station on the map to edit it.</div>
    </section>
  )
  const n = model.nodes[i], prev = model.nodes[i - 1]
  const set = (patch: Partial<typeof n>) => onChange(updateNode(model, n.key, patch))
  // a pair is two stations: offer it unless a gate is involved or the station before already has another partner
  const pairOf = prev && stages(model).find((g) => g.includes(prev))!
  const inPair = stages(model).some((g) => g.length === 2 && g.includes(n)) // a check here can't send its output back
  const canPar = !!prev && n.kind !== "gate" && n.kind !== "input" && prev.kind !== "gate" && prev.kind !== "input" && (pairOf!.length === 1 || pairOf!.includes(n))
  return (
    <section className="panel insp" aria-label="Station inspector">
      <div className="phead"><h3>Station {no(i)}</h3><span className="live">{KIND_LABEL[n.kind]}</span></div>
      <div className="bd">
        <div className="fld"><label htmlFor="f-name">Name</label>
          <input id="f-name" value={n.name} onChange={(e) => set({ name: e.target.value })} /></div>
        <div className="fld"><span className="lb" id="f-type">Type</span>
          <div className="segs" role="group" aria-labelledby="f-type">{KINDS.map(([k, l]) => (
            <button key={k} type="button" aria-pressed={n.kind === k} onClick={() => onChange(setKind(model, n.key, k))}>{l}</button>
          ))}</div></div>
        <div className="fld"><label htmlFor="f-stage">Stage</label>
          <input id="f-stage" value={n.stage ?? ""} list="f-stage-list" placeholder="None, e.g. Plan, Build, Verify"
            onChange={(e) => set({ stage: e.target.value.trim() ? e.target.value : null })} />
          <datalist id="f-stage-list">{[...new Set(model.nodes.map((o) => o.stage).filter(Boolean))].map((s) => <option key={s!} value={s!} />)}</datalist></div>
        <Assign model={model} node={n} members={members} onChange={onChange} />
        {n.kind === "agent" && (
          <div className="fld"><label htmlFor="f-agent">Agent</label>
            <select id="f-agent" value={n.agent ?? ""} onChange={(e) => set({ agent: (e.target.value || null) as AgentName | null })}>
              <option value="">Project default ({AGENT_LABEL[model.agent]})</option>
              {(Object.keys(AGENT_LABEL) as AgentName[]).map((a) => (
                <option key={a} value={a}>{AGENT_LABEL[a]}{agents.find((x) => x.name === a)?.available === false ? " (not installed)" : ""}</option>
              ))}
            </select></div>
        )}
        {(n.kind === "agent" || n.kind === "action") && (
          <ModelFields key={n.key} agent={n.agent ?? model.agent} model={n.model ?? null} effort={n.effort ?? null} onChange={set} />
        )}
        {(n.kind === "agent" || n.kind === "action") && <SessionFields model={model} node={n} onChange={set} />}
        {(n.kind === "agent" || n.kind === "action") && (
          <div className="fld"><label htmlFor="f-runs">Runs</label>
            <select id="f-runs" value={n.whenAsk != null ? "ask" : n.when != null ? "command" : "always"}
              onChange={(e) => set({ whenAsk: e.target.value === "ask" ? "" : null, when: e.target.value === "command" ? "" : null })}>
              <option value="always">Always</option>
              <option value="ask">Only if needed: a small agent decides (Haiku)</option>
              <option value="command">Only if a command succeeds</option>
            </select>
            {n.whenAsk != null && <textarea aria-label="Question for the small agent" rows={4} value={n.whenAsk}
              placeholder="A yes/no question. {{ step-id.output }} puts in an earlier station's reply."
              onChange={(e) => set({ whenAsk: e.target.value })} />}
            {n.when != null && <input aria-label="Command" value={n.when} placeholder="Shell command; a non-zero exit skips the station."
              onChange={(e) => set({ when: e.target.value })} />}
          </div>
        )}
        {(n.kind === "agent" || n.kind === "action") && n.promptFile && <PromptFile path={n.promptFile} read={readPromptFile} />}
        {(n.kind === "agent" || n.kind === "action") && !n.promptFile && (
          <div className="fld"><label htmlFor="f-prompt">Instructions</label>
            <SlashText id="f-prompt" value={n.prompt} onChange={v => set({ prompt: v })} project={project}
              agent={n.agent ?? model.agent} context={n.context ?? model.context}
              placeholder="What should the agent do? Type / for the agent's commands and skills." /></div>
        )}
        {n.kind === "agent" && linked.length > 0 && (
          <label className="check"><input type="checkbox" checked={n.linkedFolders.length > 0}
            onChange={(e) => set({ linkedFolders: e.target.checked ? linked : [] })} />
            <span>May use linked folders<small>{linked.join(", ")}. Each folder's access is set in project settings.</small></span></label>
        )}
        {n.kind === "check" && (
          <div className="fld"><label htmlFor="f-cmd">Command</label>
            <input id="f-cmd" className="mono" value={n.run} onChange={(e) => set({ run: e.target.value })} />
            <span className="lb">Passes when the command exits with 0.</span></div>
        )}
        {n.kind === "check" && <RunsOn key={"m" + n.key} machine={n.machine ?? null} onChange={(machine) => set({ machine })} />}
        {n.kind === "check" && !inPair && (
          <div className="fld"><label htmlFor="f-onfail">On fail, send to</label>
            <select id="f-onfail" value={n.back ?? ""} onChange={(e) => set({ back: e.target.value || null })}>
              <option value="">Nowhere (stop and ask me)</option>
              {model.nodes.slice(0, i).map((o, j) => (o.kind === "agent" || o.kind === "action") &&
                <option key={o.key} value={o.key}>{no(j)} {o.name}</option>)}
            </select>
            <span className="lb">That station gets the end of the command's output and works again; then the check runs again.</span></div>
        )}
        {n.kind === "check" && !inPair && n.back && (
          <div className="fld"><label htmlFor="f-tries">Tries</label>
            <input id="f-tries" type="number" min={1} max={10} value={n.tries ?? 3}
              onChange={(e) => set({ tries: Math.min(10, Math.max(1, Math.round(+e.target.value) || 3)) })} />
            <span className="lb">Runs of the check, the first one included, before it stops and asks you.</span></div>
        )}
        {n.kind === "gate" && (
          <div className="fld"><label htmlFor="f-back">If you send it back, go to</label>
            <select id="f-back" value={n.back ?? ""} onChange={(e) => set({ back: e.target.value || null })}>
              <option value="">Nowhere (this gate can only approve)</option>
              {model.nodes.slice(0, i).map((o, j) => <option key={o.key} value={o.key}>{no(j)} {o.name}</option>)}
            </select></div>
        )}
        {n.kind === "input" && (
          <FieldsEditor fields={n.fields} onChange={(fields) => set({ fields })} taken={fieldIds(model, n.fields)} idPrefix="f-fields" />
        )}
        {canPar && (
          <label className="check"><input type="checkbox" checked={n.par} onChange={(e) => set({ par: e.target.checked, ...(n.kind === "check" && e.target.checked ? { back: null } : {}) })} />
            <span>Run at the same time as the station before<small>Both must finish before the line continues.</small></span></label>
        )}
        <button type="button" className="danger" disabled={model.nodes.length < 2}
          onClick={() => { const r = removeNode(model, n.key); onChange(r.model); onSelect(r.select) }}>Remove station</button>
      </div>
    </section>
  )
}
