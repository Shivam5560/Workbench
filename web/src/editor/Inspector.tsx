// The station inspector: the prototype's drawInsp(), driven by the pure editor model.
import { FieldsEditor } from "./FieldsEditor"
import { AGENT_LABEL, fieldIds, removeNode, setKind, stages, updateNode, type AgentName, type EdModel, type Effort, type Kind } from "./model"
import "./editor.css"

export type AgentInfo = { name: string; label: string; available: boolean; reason: string }
type Props = {
  model: EdModel
  selectedKey: string | null
  agents: AgentInfo[]
  linked?: string[] // linked folder names for this project
  onChange: (m: EdModel) => void
  onSelect: (key: string | null) => void
}

// Claude Code takes these CLI aliases, so it gets a picker; Codex and Copilot model names change too often to list.
const CLAUDE_MODELS = [["opus", "Opus"], ["sonnet", "Sonnet"], ["haiku", "Haiku"]]
const EFFORTS: [Effort, string][] = [["low", "Low"], ["medium", "Medium"], ["high", "High"], ["xhigh", "Extra high"], ["max", "Max"]]
const KINDS: [Kind, string][] = [["agent", "Agent"], ["gate", "Gate"], ["check", "Check"], ["action", "Action"], ["input", "Input"]]
const KIND_LABEL: Record<Kind, string> = { agent: "Agent step", gate: "Gate", check: "Check", action: "Action", input: "Input" }
const no = (i: number) => String(i + 1).padStart(2, "0")

export function Inspector({ model, selectedKey, agents, linked = [], onChange, onSelect }: Props) {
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
          <div className="fld"><label htmlFor="f-model">Model</label>
            {(n.agent ?? model.agent) === "claude-code"
              ? <select id="f-model" value={n.model ?? ""} onChange={(e) => set({ model: e.target.value || null })}>
                  <option value="">Default (Claude Code's own setting)</option>
                  {CLAUDE_MODELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  {n.model && !CLAUDE_MODELS.some(([v]) => v === n.model) && <option value={n.model}>{n.model}</option>}
                </select>
              : <input id="f-model" value={n.model ?? ""} placeholder="Default (the agent's own setting), or a model name"
                  onChange={(e) => set({ model: e.target.value.trim() || null })} />}</div>
        )}
        {(n.kind === "agent" || n.kind === "action") && (n.agent ?? model.agent) !== "github-copilot" && (
          <div className="fld"><label htmlFor="f-effort">Effort</label>
            <select id="f-effort" value={n.effort ?? ""} onChange={(e) => set({ effort: (e.target.value || null) as Effort | null })}>
              <option value="">Default (the agent's own setting)</option>
              {EFFORTS.map(([v, l]) => <option key={v} value={v}>{l}{v === "max" && (n.agent ?? model.agent) === "codex" ? " (Codex uses Extra high)" : ""}</option>)}
            </select></div>
        )}
        {(n.kind === "agent" || n.kind === "action") && (
          <div className="fld"><label htmlFor="f-prompt">Instructions</label>
            <textarea id="f-prompt" value={n.prompt} onChange={(e) => set({ prompt: e.target.value })}
              placeholder="What should the agent do? A slash command like /code-review works too." /></div>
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
          <label className="check"><input type="checkbox" checked={n.par} onChange={(e) => set({ par: e.target.checked })} />
            <span>Run at the same time as the station before<small>Both must finish before the line continues.</small></span></label>
        )}
        <button type="button" className="danger" disabled={model.nodes.length < 2}
          onClick={() => { const r = removeNode(model, n.key); onChange(r.model); onSelect(r.select) }}>Remove station</button>
      </div>
    </section>
  )
}
