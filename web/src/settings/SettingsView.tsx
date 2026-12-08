// Project settings: the prototype's data-v="st" view and renderSettings(). Browser alerts are muted in the sidebar foot.
import { useEffect, useState, type FormEvent } from "react"
import { getAgents, getProjectSettings, setLinkedFolder, setProjectAgent, setProjectBudget, type Access, type LinkedFolder, type Project } from "../api"
import type { AgentInfo } from "../editor/Inspector"
import { AGENT_LABEL, type AgentName } from "../editor/model"
import { lineName } from "../shell/Shell"
import "../run/run.css"
import "../home/home.css"
import "./settings.css"
import { Alerts } from "./Alerts"
import { Machines } from "./Machines"
import { Shared } from "./Shared"

const DETAIL: Record<AgentName, string> = {
  "claude-code": "Reads CLAUDE.md, skills, hooks and MCP servers",
  codex: "Reads AGENTS.md and the Codex config",
  "github-copilot": "Reads the Copilot instructions file",
}
export const ACCESS: [Access, string][] = [
  ["ask", "Ask each time"], ["read", "Always allow, read only"], ["rw", "Always allow, read and write"], ["never", "Never allow"],
]

const FolderIcon = () => (
  <svg className="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M1.8 4.2c0-.6.4-1 1-1h3.4l1.5 1.6h5.5c.6 0 1 .4 1 1v6.9c0 .6-.4 1-1 1H2.8c-.6 0-1-.4-1-1z" /></svg>
)
const msg = (e: any) => String(e?.message ?? e)

type Props = { project: Project; onAgentChange?: (agent: AgentName) => void }

export function SettingsView({ project, onAgentChange }: Props) {
  const [agents, setAgents] = useState<AgentInfo[]>([])
  const [agent, setAgent] = useState<AgentName | null>(null)
  const [linked, setLinked] = useState<LinkedFolder[]>([])
  const [budget, setBudget] = useState("")
  const [savedBudget, setSavedBudget] = useState<number | null>(null)
  const [adding, setAdding] = useState<string | null>(null) // the Add a folder input; null = closed
  const [error, setError] = useState("")
  const key = project.key

  useEffect(() => {
    getAgents().then(setAgents, () => {})
    getProjectSettings(key).then(s => { setAgent(s.agent); setLinked(s.linked); setBudget(String(s.budget_usd)); setSavedBudget(s.budget_usd) }, e => setError(msg(e)))
  }, [key])

  const pick = (a: AgentName) => {
    if (a === agent) return
    const was = agent
    setAgent(a); setError("")
    setProjectAgent(key, a).then(() => onAgentChange?.(a), e => { setAgent(was); setError(msg(e)) })
  }
  const setAccess = (f: LinkedFolder, access: Access) => {
    setError("")
    setLinkedFolder(key, f.path, access).then(n => setLinked(ls => ls.map(x => (x.path === f.path ? n : x))), e => setError(msg(e)))
  }
  const saveBudget = (e: FormEvent) => {
    e.preventDefault()
    const v = Number(budget)
    if (!(v > 0)) { setError("The budget must be more than $0."); return }
    setError("")
    setProjectBudget(key, v).then(r => { setSavedBudget(r.budget_usd); setBudget(String(r.budget_usd)) }, err => setError(msg(err)))
  }
  const add = (e: FormEvent) => {
    e.preventDefault()
    const path = (adding ?? "").trim()
    if (!path) return
    setError("")
    setLinkedFolder(key, path, "ask").then(n => { setLinked(ls => [...ls.filter(x => x.path !== n.path), n]); setAdding(null) },
      err => setError(msg(err)))
  }

  return (
    <div className="view st" data-line={lineName(project.line_index)}>
      <header className="head">
        <div className="crumbs">{project.name} <span>/</span> <b>Project settings</b></div>
        <div className="title"><h2>Project settings</h2><span className="key">{project.path}</span></div>
      </header>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="stbody">
        <section className="scard" aria-labelledby="st-agent">
          <h3 id="st-agent">Agent</h3>
          <p>The agent that runs this project's steps by default. A single step can use a different one in the pipeline editor. Pipelines are saved in the default agent's folder.</p>
          <div className="agents" role="radiogroup" aria-labelledby="st-agent">
            {(Object.keys(AGENT_LABEL) as AgentName[]).map(a => {
              const info = agents.find(x => x.name === a)
              return (
                <button key={a} type="button" role="radio" aria-checked={agent === a} className="agent" onClick={() => pick(a)}>
                  <i className="radio" aria-hidden="true" /><b>{AGENT_LABEL[a]}</b><span className="det">{DETAIL[a]}</span>
                  {info && <span className={"ok" + (info.available ? "" : " no")} title={info.available ? info.reason : undefined}>
                    <i />{info.available ? "Found on this machine" : "Not found on PATH"}</span>}
                </button>
              )
            })}
          </div>
          <p className="small">Codex and GitHub Copilot don't stop to ask. Codex works in its sandbox: it changes only this folder and folders you allow to change. Copilot may read and write files but not run commands, and it can write into folders set to read only. Codex and Copilot can still read folders set to Never allow, and secret files such as .env: Workbench can't stop them reading. Neither can show a Your-turn card, so neither can take messages during a step.</p>
        </section>
        <section className="scard" aria-labelledby="st-budget">
          <h3 id="st-budget">Run budget</h3>
          <p>How much a run may spend on agents before it stops and asks you. The start form uses this; you can change it there for one run. When a run reaches it, you choose to allow $5.00 more or stop.</p>
          <form className="budget" onSubmit={saveBudget}>
            <label htmlFor="st-budget-usd">Default budget per run (USD)</label>
            <input id="st-budget-usd" className="mono" type="number" min="0.5" step="0.5" inputMode="decimal" value={budget} onChange={e => setBudget(e.target.value)} />
            <button className="gbtn" type="submit" disabled={!budget || Number(budget) === savedBudget}>Save</button>
          </form>
        </section>
        <Alerts projectKey={key} />
        <Shared projectKey={key} />
        <Machines />
        <section className="scard" aria-labelledby="st-links">
          <h3 id="st-links">Linked folders</h3>
          <p>Other repos the agents may look at, such as the frontend for this backend. Found in this project's CLAUDE.md, or added by you. Each folder is asked about the first time an agent needs it, unless you allow it here.</p>
          <div className="links">
            {linked.map(f => (
              <div key={f.path} className="link">
                <span className="ic"><FolderIcon /></span>
                <div><b>{f.shown}</b><small>{f.quote ? `${f.source}: "${f.quote}"` : f.source}</small></div>
                <select aria-label={`Access for ${f.shown}`} value={f.access} onChange={e => setAccess(f, e.target.value as Access)}>
                  {ACCESS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
              </div>
            ))}
            {!linked.length && <p className="small">No linked folders yet.</p>}
            {adding === null
              ? <button type="button" className="add" onClick={() => setAdding("")}><FolderIcon />Add a folder…</button>
              : <form className="addf" onSubmit={add}>
                  <input className="mono" aria-label="Folder path" autoFocus value={adding} onChange={e => setAdding(e.target.value)} placeholder="../shared-contracts" />
                  <button className="gbtn p" type="submit" disabled={!adding.trim()}>Add</button>
                  <button className="gbtn" type="button" onClick={() => setAdding(null)}>Cancel</button>
                </form>}
          </div>
          <p className="small" style={{ marginTop: 12 }}>Claude Code gets allowed folders as extra working directories (<code>--add-dir</code>) and asks the first time it reaches into a folder set to ask. Codex and GitHub Copilot can't ask during a step, so they are only handed folders you always allow, though they can still read others. "Always allow" is saved on this machine, in Workbench's own settings.</p>
        </section>
      </div>
    </div>
  )
}
