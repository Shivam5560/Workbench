import { useEffect, useState, type FormEvent } from "react"
import { ApiError, getAgents, getPipelines, getProjectSettings, pickFiles, startRun, type PipelineError, type PipelineInfo, type Project } from "../api"
import type { AgentInfo } from "../editor/Inspector"
import { FieldInputs, cleanValues, initialValues, missingRequired, type Values } from "../fields/Fields"
import { alertsOn, askNotifyPermission } from "../shell/alerts"
import { lineName } from "../shell/Shell"
import "../run/run.css"
import "./home.css"

type Props = {
  project: Project; tick: number
  onStarted: (runId: number, key: string) => void
  onEdit: (key: string, file: string | null) => void // file null: a new pipeline
}

export function ProjectPage({ project, tick, onStarted, onEdit }: Props) {
  const [pipes, setPipes] = useState<PipelineInfo[]>([])
  const [bad, setBad] = useState<PipelineError[]>([])
  const [file, setFile] = useState("")
  const [title, setTitle] = useState("")
  const [branch, setBranch] = useState("")
  const [budget, setBudget] = useState("")
  const [error, setError] = useState("")
  const [queued, setQueued] = useState<{ id: number; ahead: number } | null>(null)
  const [busy, setBusy] = useState(false)
  const [values, setValues] = useState<Values>({})
  const [fieldErr, setFieldErr] = useState<Record<string, string>>({})
  const [agents, setAgents] = useState<AgentInfo[]>([])
  const selected = project.key
  useEffect(() => { getAgents().then(setAgents, () => {}) }, [])
  const chosen = pipes.find(p => p.file === file)
  const fields = chosen?.inputs ?? []
  const lacking = missingRequired(fields, values)
  useEffect(() => { setValues(initialValues(fields)); setFieldErr({}) }, [file]) // eslint-disable-line react-hooks/exhaustive-deps
  const used = new Set((chosen?.steps as { agent: string | null }[] | undefined ?? []).map(s => s.agent))
  const missing = agents.filter(a => !a.available && used.has(a.name))

  useEffect(() => { setPipes([]); setBad([]); setFile(""); setQueued(null); setError("") }, [selected])
  useEffect(() => { getProjectSettings(selected).then(s => setBudget(String(s.budget_usd)), () => {}) }, [selected])
  useEffect(() => {
    getPipelines(selected).then(r => {
      setPipes(r.pipelines); setBad(r.errors)
      setFile(f => (r.pipelines.some(p => p.file === f) ? f : (r.pipelines.find(p => p.default) ?? r.pipelines[0])?.file ?? ""))
    }).catch(e => setError(String(e.message ?? e)))
  }, [selected, tick])

  const start = async (e: FormEvent) => {
    e.preventDefault()
    if (!file || !title.trim() || lacking.length) return
    if (alertsOn()) askNotifyPermission() // a click is the moment a browser allows the permission prompt
    setError(""); setFieldErr({}); setBusy(true)
    try {
      const r = await startRun(selected, { pipeline_file: file, title: title.trim(), branch: branch.trim() || null, inputs: cleanValues(fields, values),
        ...(Number(budget) > 0 ? { budget_usd: Number(budget) } : {}) })
      if (r.queue_position > 0) setQueued({ id: r.run_id, ahead: r.queue_position })
      else onStarted(r.run_id, selected)
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 422 && err.body?.field) setFieldErr({ [err.body.field]: err.message })
      else setError(String(err.message ?? err))
    }
    setBusy(false)
  }

  return (
    <div className="view home">
      <header className="head">
        <div className="crumbs">{project.name} <span>/</span> <b>Pipelines</b></div>
        <div className="title"><h2>{project.name}</h2></div>
      </header>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="lines">
        <form className="scard" data-line={lineName(project.line_index)} onSubmit={start}>
          <h3>Start a run on {project.name}</h3>
          <p>Each run works in this folder, or in its own worktree when you name another branch.</p>
          <div className="fields">
            <div className="fld"><label htmlFor="f-pipe">Pipeline</label>
              <select id="f-pipe" value={file} onChange={e => setFile(e.target.value)} disabled={!pipes.length}>
                {pipes.map(p => <option key={p.file} value={p.file}>{p.name}{p.default ? " (default)" : ""}</option>)}
              </select></div>
            <div className="fld"><label htmlFor="f-title">Title</label>
              <input id="f-title" value={title} onChange={e => setTitle(e.target.value)} placeholder="BRK-1482 Fee cap before FX conversion" /></div>
            <div className="fld"><label htmlFor="f-branch">Branch</label>
              <input id="f-branch" className="mono" value={branch} onChange={e => setBranch(e.target.value)} placeholder="Current branch" /></div>
            <div className="fld"><label htmlFor="f-budget">Budget (USD)</label>
              <input id="f-budget" className="mono" type="number" min="0.5" step="0.5" inputMode="decimal" value={budget}
                onChange={e => setBudget(e.target.value)} placeholder="Project default" /></div>
          </div>
          {fields.length > 0 && (
            <div className="fields">
              <FieldInputs fields={fields} values={values} onChange={setValues} pickFiles={pickFiles} idPrefix="in" errors={fieldErr} />
            </div>)}
          {missing.map(a => (
            <p key={a.name} className="err" role="alert">
              {a.name === "claude-code" ? "Claude Code not found. Install Claude Code, then restart workbench." : `${a.label} not found. Install it, then start the run again.`}
              {a.reason && <> <small className="mono">{a.reason}</small></>}
            </p>
          ))}
          <div className="startrow">
            <button className="gbtn p" type="submit" disabled={busy || !file || !title.trim() || lacking.length > 0 || missing.length > 0}>{busy ? "Starting…" : "Start run"}</button>
            {queued && <>
              <span className="small">Queued: {queued.ahead} {queued.ahead === 1 ? "run" : "runs"} ahead in this folder. It starts when the folder is free.</span>
              <button className="gbtn" type="button" onClick={() => onStarted(queued.id, project.key)}>Open run</button>
            </>}
          </div>
        </form>
        <section className="scard pipes" data-line={lineName(project.line_index)} aria-label="Pipelines">
          <h3>Pipelines</h3>
          {pipes.map(p => (
            <div key={p.file} className="prow">
              <span><b>{p.name}</b>{p.default && <span className="chip">Default pipeline</span>}<code>{p.file}</code></span>
              <button className="gbtn" type="button" aria-label={`Edit ${p.name}`} onClick={() => onEdit(project.key, p.file)}>Edit</button>
            </div>
          ))}
          {bad.map(b => (
            <div key={b.file} className="prow">
              <span><code>{b.file}{b.line ? `:${b.line}` : ""}</code><small>{b.message}</small></span>
              <button className="gbtn" type="button" aria-label={`Edit ${b.file}`} onClick={() => onEdit(project.key, b.file)}>Edit</button>
            </div>
          ))}
          {!pipes.length && !bad.length && (
            <div className="prow"><span><small>No pipelines yet.</small></span>
              <button className="gbtn p" type="button" onClick={() => onEdit(project.key, null)}>Create a pipeline</button></div>
          )}
          <button className="newp" type="button" onClick={() => onEdit(project.key, null)}>New pipeline</button>
        </section>
      </div>
    </div>
  )
}
