// The pipeline editor screen: the prototype's data-v="ed" view, saving through PUT /pipelines with an etag.
import { useEffect, useMemo, useState } from "react"
import { ApiError, getAgents, getPipelineFile, getProjectSettings, getPromptFile, getShared, savePipeline, type Member } from "../api"
import { LineMap } from "../lineMap/LineMap"
import type { LineName } from "../shell/Shell"
import { ConfirmBar } from "./ConfirmBar"
import { FieldsEditor } from "./FieldsEditor"
import { Inspector, type AgentInfo, CONTEXT_LABEL } from "./Inspector"
import { blankModel, fieldIds, fromPipeline, insertAfter, stages, stepIds, toStations, type AgentName, type EdModel, type Kind, type PipelineJson, type Context } from "./model"
import { AGENT_DIRS, toYaml } from "./yaml"
import { YamlPane } from "./YamlPane"
import "../run/run.css"
import "../lineMap/lineMap.css"
import "./editor.css"

type Props = {
  projectKey: string
  projectName: string
  file: string | null // null: a new pipeline
  defaultAgent?: AgentName // the project agent a new pipeline starts with
  lineColor: LineName
  onDirtyChange: (dirty: boolean) => void
  onClose: () => void
}
type Err = { status: number; message: string; line: number | null }
type Loaded = { model: EdModel; file: string | null; etag: string | null; raw: string | null }

const ADD: [Kind, string, string][] = [["agent", "", "Agent step"], ["gate", "g", "Gate"], ["check", "c", "Check"], ["action", "a", "Action"], ["input", "i", "Input"]]
const slug = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "pipeline"
const pathOf = (m: EdModel, file: string | null) => file ?? `${AGENT_DIRS[m.agent]}/pipelines/${slug(m.name)}.yaml`
// Files the editor would change the meaning of, or could never save: shown read-only instead.
function readOnlyReason(p: PipelineJson, file: string): string | null {
  if (p.steps.some(s => "parallel" in s && s.parallel.length > 2))
    return "This pipeline runs 3 or more stations at the same time. Edit it in a text editor."
  const dir = file.split("/")[0]
  if (dir !== AGENT_DIRS[p.agent]) return `This file's agent (${p.agent}) doesn't match its folder (${dir}/pipelines). Edit it in a text editor.`
  return null
}
const errOf = (e: any): Err => e instanceof ApiError ? { status: e.status, message: e.message, line: e.line } : { status: 0, message: String(e?.message ?? e), line: null }

export function EditorView({ projectKey, projectName, file: initialFile, defaultAgent, lineColor, onDirtyChange, onClose }: Props) {
  const [model, setModel] = useState<EdModel | null>(null)
  const [file, setFile] = useState(initialFile)
  const [etag, setEtag] = useState<string | null>(null)
  const [base, setBase] = useState("") // the YAML last loaded or saved, as the editor writes it
  const [sel, setSel] = useState<string | null>(null)
  const [flash, setFlash] = useState<{ key: string; n: number } | null>(null)
  const [err, setErr] = useState<Err | null>(null)
  const [savedTo, setSavedTo] = useState(false)
  const [busy, setBusy] = useState(false)
  const [rewrites, setRewrites] = useState(false) // the file on disk isn't in the editor's layout
  const [askDiscard, setAskDiscard] = useState(false)
  const [broken, setBroken] = useState<{ yaml: string; message: string; line: number | null } | null>(null)
  const [agents, setAgents] = useState<AgentInfo[]>([])
  const [linked, setLinked] = useState<string[]>([])
  const [members, setMembers] = useState<Member[]>([])
  const pipePath = model ? pathOf(model, file) : null
  const readPromptFile = useMemo(() => (p: string) => getPromptFile(projectKey, pipePath ?? "", p), [projectKey, pipePath])

  const show = (l: Loaded) => {
    const text = toYaml(l.model, pathOf(l.model, l.file)).text
    setModel(l.model); setFile(l.file); setEtag(l.etag); setBase(text); setRewrites(l.raw !== null && l.raw !== text)
    setErr(null); setSavedTo(false); setBroken(null); setAskDiscard(false)
  }
  const load = () => {
    if (!file) return show({ model: blankModel(defaultAgent), file: null, etag: null, raw: null })
    getPipelineFile(projectKey, file).then(r => {
      const why = readOnlyReason(r.pipeline, r.file)
      if (why) setBroken({ yaml: r.yaml, message: why, line: null })
      else show({ model: fromPipeline(r.pipeline), file: r.file, etag: r.etag, raw: r.yaml })
    }, e => {
      if (e instanceof ApiError && e.status === 422 && typeof e.body?.yaml === "string") setBroken({ yaml: e.body.yaml, message: e.message, line: e.line })
      else setErr(errOf(e))
    })
  }
  useEffect(load, [projectKey]) // load once; Discard calls load again
  useEffect(() => { getAgents().then(setAgents, () => {}) }, [])
  useEffect(() => { getProjectSettings(projectKey).then(s => setLinked((s.linked ?? []).map(f => f.name)), () => setLinked([])) }, [projectKey])
  useEffect(() => { getShared(projectKey).then(s => setMembers(s.members), () => setMembers([])) }, [projectKey])

  const path = model ? pathOf(model, file) : file ?? ""
  const yaml = useMemo(() => model && toYaml(model, path), [model, path])
  const dirty = !!yaml && yaml.text !== base

  useEffect(() => { onDirtyChange(dirty) }, [dirty, onDirtyChange])
  useEffect(() => { if (!dirty) setAskDiscard(false) }, [dirty]) // undoing the edits closes "Discard your changes?"
  useEffect(() => {
    if (!dirty) return
    const stop = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = "" }
    window.addEventListener("beforeunload", stop)
    return () => window.removeEventListener("beforeunload", stop)
  }, [dirty])

  const edit = (m: EdModel, key = sel) => {
    setModel(m); setSavedTo(false)
    if (err?.status === 422) setErr(null)
    if (key) setFlash(f => ({ key, n: (f?.n ?? 0) + 1 }))
  }
  const insert = (after: string | null, kind: Kind) => {
    const r = insertAfter(model!, after, kind)
    setSel(r.key); edit(r.model, r.key)
  }
  const save = async () => {
    if (!yaml) return
    setBusy(true); setErr(null)
    try {
      const r = await savePipeline(projectKey, { file, yaml: yaml.text, etag })
      setFile(r.file); setEtag(r.etag); setBase(yaml.text); setSavedTo(true); setRewrites(false)
    } catch (e) {
      const x = errOf(e)
      setErr(x)
      const key = x.line ? yaml.lines[x.line - 1]?.key : null
      if (key) setSel(key)
    }
    setBusy(false)
  }

  const crumbs = (
    <div className="crumbs">{projectName} <span>/</span>
      <button type="button" className="crumb" onClick={onClose}>Pipelines</button> <span>/</span>
      <b>{file ? file.split("/").pop() : "New pipeline"}</b></div>
  )

  if (broken) return (
    <div className="view ed" data-line={lineColor}>
      <header className="head">{crumbs}<div className="title"><h2>{file?.split("/").pop()}</h2></div></header>
      <p className="err" role="alert">{broken.line ? `Line ${broken.line}: ` : ""}{broken.message}</p>
      <div className="edbody ro">
        <YamlPane path={file ?? ""} lines={broken.yaml.replace(/\n$/, "").split("\n").map(text => ({ text, key: null }))}
          selectedKey={null} badLine={broken.line} flash={null} />
      </div>
    </div>
  )
  if (!model || !yaml) return (
    <div className="view ed" data-line={lineColor}>
      <header className="head">{crumbs}</header>
      {err && <p className="err" role="alert">{err.message}</p>}
    </div>
  )

  const ids = stepIds(model)
  const st = stages(model)
  const chip = err ? (err.line ? `Line ${err.line}: ${err.message}` : err.message)
    : dirty ? "Unsaved changes" : savedTo ? `Saved to ${AGENT_DIRS[model.agent]}/pipelines/` : "Saved"
  return (
    <div className="view ed" data-line={lineColor}>
      <header className="head">
        {crumbs}
        <div className="hact">
          {rewrites && <span className="ednote">Saving rewrites this file in the editor's layout. Comments are not kept.</span>}
          <span className={"chip" + (err ? " err" : dirty ? " dirty" : savedTo ? " ok" : "")} data-f="savedstate" role="status">{chip}</span>
          <label className="gbtn tog">Context
            <select aria-label="Pipeline context" title="How much of each agent's setup its stations load" value={model.context ?? "full"}
              onChange={e => edit({ ...model, context: e.target.value as Context }, null)}>
              {(Object.keys(CONTEXT_LABEL) as Context[]).map(c => <option key={c} value={c}>{CONTEXT_LABEL[c]}</option>)}
            </select></label>
          <label className="gbtn tog"><input type="checkbox" checked={model.isDefault} onChange={e => edit({ ...model, isDefault: e.target.checked }, null)} />Default</label>
          <button className="gbtn" type="button" onClick={() => (dirty ? setAskDiscard(true) : load())} disabled={busy}>Discard changes</button>
          <button className="gbtn p" type="button" onClick={save} disabled={busy}>Save pipeline</button>
        </div>
        <div className="title">
          <input className="h2" aria-label="Pipeline name" value={model.name} size={Math.max(6, model.name.length + 1)}
            onChange={e => edit({ ...model, name: e.target.value }, null)} />
          {model.isDefault && <span className="chip">Default pipeline</span>}
        </div>
      </header>
      {askDiscard && <ConfirmBar message="Discard your changes?" onDiscard={load} onKeep={() => setAskDiscard(false)} />}
      <div className="edbody">
        <div className="edleft">
          <section className="mapcard" aria-label="Pipeline editor map">
            <div className="toolrow">
              <span>Add a station</span>
              {ADD.map(([k, c, label]) => (
                <button key={k} className="add" type="button" onClick={() => insert(sel, k)}><i className={c || undefined} />{label}</button>
              ))}
              <span className="r">Click a station to edit it · + inserts one</span>
            </div>
            <LineMap stations={toStations(model)} lineColor={lineColor} selected={sel ? ids[sel] : null}
              onSelect={id => setSel(model.nodes.find(n => ids[n.key] === id)?.key ?? null)}
              edit={{ onInsert: i => insert(st[i][st[i].length - 1].key, "agent") }} />
          </section>
          <YamlPane path={path} lines={yaml.lines} selectedKey={sel} badLine={err?.line ?? null} flash={flash} />
        </div>
        <div className="edright">
          <Inspector model={model} selectedKey={sel} agents={agents} linked={linked} members={members} project={projectKey} onChange={m => edit(m)} onSelect={setSel}
            readPromptFile={readPromptFile} />
          <section className="panel insp" aria-label="Run inputs">
            <div className="phead"><h3>Run inputs</h3></div>
            <div className="bd">
              <span className="lb">Fields on the Start run form.</span>
              <FieldsEditor fields={model.inputs} onChange={inputs => edit({ ...model, inputs }, null)} taken={fieldIds(model, model.inputs)} idPrefix="f-inputs" />
            </div>
          </section>
        </div>
      </div>
    </div>
  )
}
