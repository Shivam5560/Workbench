import { useEffect, useState, type FormEvent } from "react"
import { ApiError, addSdlc, getAgents, getPipelines, getProjectSettings, pickFiles, startRun, type Changes, type Placed, type PipelineError, type PipelineInfo, type Project } from "../api"
import type { AgentInfo } from "../editor/Inspector"
import { FieldInputs, cleanValues, initialValues, missingRequired, type Values } from "../fields/Fields"
import { alertsOn, askNotifyPermission } from "../shell/alerts"
import { lineName } from "../shell/Shell"
import "../run/run.css"
import { Placement } from "./Placement"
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
  const [here, setHere] = useState(false) // run on the branch in this folder, rather than in a worktree
  const [changes, setChanges] = useState<Changes>("ask")
  const [dirty, setDirty] = useState<string[]>([]) // uncommitted files, as of the last decision
  const [budget, setBudget] = useState("")
  const [error, setError] = useState("")
  const [queued, setQueued] = useState<{ id: number; ahead: number } | null>(null)
  const [busy, setBusy] = useState(false)
  const [values, setValues] = useState<Values>({})
  const [fieldErr, setFieldErr] = useState<Record<string, string>>({})
  const [agents, setAgents] = useState<AgentInfo[]>([])
  const [added, setAdded] = useState(0) // the SDLC pipeline was just added: list the pipelines again
  const [sdlcNote, setSdlcNote] = useState("")
  const selected = project.key
  useEffect(() => { getAgents().then(setAgents, () => {}) }, [])
  const chosen = pipes.find(p => p.file === file)
  const fields = chosen?.inputs ?? []
  const lacking = missingRequired(fields, values)
  useEffect(() => { setValues(initialValues(fields)); setFieldErr({}) }, [file]) // eslint-disable-line react-hooks/exhaustive-deps
  const used = new Set((chosen?.steps as { agent: string | null }[] | undefined ?? []).map(s => s.agent))
  const missing = agents.filter(a => !a.available && used.has(a.name))

  useEffect(() => { setPipes([]); setBad([]); setFile(""); setQueued(null); setError(""); setBranch(""); setHere(false); setChanges("ask"); setDirty([]); setSdlcNote("") }, [selected])
  const placed = (p: Placed) => { setBranch(p.branch ?? ""); setHere(p.mode === "branch"); setChanges("ask"); setDirty(p.dirty) }
  const undecided = here && dirty.length > 0 && changes === "ask"
  useEffect(() => { getProjectSettings(selected).then(s => setBudget(String(s.budget_usd)), () => {}) }, [selected])
  useEffect(() => {
    getPipelines(selected).then(r => {
      setPipes(r.pipelines); setBad(r.errors)
      setFile(f => (r.pipelines.some(p => p.file === f) ? f : (r.pipelines.find(p => p.default) ?? r.pipelines[0])?.file ?? ""))
    }).catch(e => setError(String(e.message ?? e)))
  }, [selected, tick, added])
  const hasSdlc = [...pipes.map(p => p.file), ...bad.map(b => b.file)].some(f => f.endsWith("/sdlc.yaml"))
  const addSdlcPipeline = async () => {
    setSdlcNote("")
    try {
      const r = await addSdlc(selected)
      setSdlcNote(r.note ?? (r.missing.length ? `Added. Install these plugins for every station to have its skills: ${r.missing.join(", ")}.` : "Added, with the plugins it uses."))
      setAdded(n => n + 1)
    } catch (e) { setSdlcNote(String((e as Error).message ?? e)) }
  }

  const start = async (e: FormEvent) => {
    e.preventDefault()
    if (!file || !title.trim() || lacking.length || (here && !branch.trim()) || undecided) return
    if (alertsOn()) askNotifyPermission() // a click is the moment a browser allows the permission prompt
    setError(""); setFieldErr({}); setBusy(true)
    try {
      const r = await startRun(selected, { pipeline_file: file, title: title.trim(), branch: branch.trim() || null, inputs: cleanValues(fields, values),
        ...(here ? { switch: changes } : {}),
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
          <p>Each run works in this folder, in its own worktree when you name another branch, or on a new branch here.</p>
          <Placement projectKey={selected} agents={agents} onPlaced={placed} />
          <div className="fields">
            <div className="fld"><label htmlFor="f-pipe">Pipeline</label>
              <select id="f-pipe" value={file} onChange={e => setFile(e.target.value)} disabled={!pipes.length}>
                {pipes.map(p => <option key={p.file} value={p.file}>{p.name}{p.default ? " (default)" : ""}</option>)}
              </select></div>
            <div className="fld"><label htmlFor="f-title">Title</label>
              <input id="f-title" value={title} onChange={e => setTitle(e.target.value)} placeholder="Short description of this change" /></div>
            <div className="fld"><label htmlFor="f-branch">Branch</label>
              <input id="f-branch" className="mono" value={branch} onChange={e => setBranch(e.target.value)} placeholder="Current branch" /></div>
            <div className="fld"><label htmlFor="f-budget">Budget (USD)</label>
              <input id="f-budget" className="mono" type="number" min="0.5" step="0.5" inputMode="decimal" value={budget}
                onChange={e => setBudget(e.target.value)} placeholder="Project default" /></div>
          </div>
          <div className="placerow">
            <div className="fld"><label htmlFor="f-in">Runs in</label>
              <select id="f-in" value={here ? "here" : "auto"} onChange={e => setHere(e.target.value === "here")}>
                <option value="auto">Worktree, or this folder for the current branch</option>
                <option value="here">This folder, switched to the branch</option>
              </select></div>
            {here && <div className="fld"><label htmlFor="f-changes">Uncommitted changes{dirty.length > 0 && ` (${dirty.length})`}</label>
              <select id="f-changes" value={changes} onChange={e => setChanges(e.target.value as Changes)}>
                <option value="ask">Choose if there are any</option>
                <option value="bring">Bring them to the branch</option>
                <option value="stash">Stash them</option>
                <option value="commit">Commit them first, here</option>
              </select></div>}
          </div>
          {undecided && <p className="small">You have uncommitted files ({dirty.slice(0, 3).join(", ")}{dirty.length > 3 ? ", …" : ""}). Choose what to do with them.</p>}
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
            <button className="gbtn p" type="submit" disabled={busy || !file || !title.trim() || lacking.length > 0 || missing.length > 0 || (here && !branch.trim()) || undecided}>{busy ? "Starting…" : "Start run"}</button>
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
          {!hasSdlc && (
            <div className="prow"><span><b>SDLC: requirement to PR</b><small>Spec, plan, build, code, UX and QA review, then a PR. Fix rounds re-check only the fix.</small></span>
              <button className="gbtn p" type="button" onClick={addSdlcPipeline}>Add SDLC pipeline</button></div>
          )}
          {sdlcNote && <p className="small" role="status">{sdlcNote}</p>}
          <button className="newp" type="button" onClick={() => onEdit(project.key, null)}>New pipeline</button>
        </section>
      </div>
    </div>
  )
}
