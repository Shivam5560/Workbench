import { useEffect, useState } from "react"
import { placeRun, type Placed } from "../api"
import type { AgentInfo } from "../editor/Inspector"

type Props = { projectKey: string; agents: AgentInfo[]; onPlaced: (p: Placed) => void }

// "Describe it": an agent you pick suggests a branch here or a worktree. It only fills the form; Start runs it.
export function Placement({ projectKey, agents, onPlaced }: Props) {
  const [query, setQuery] = useState("")
  const [agent, setAgent] = useState("")
  const [got, setGot] = useState<Placed | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const ready = agents.filter(a => a.available)
  const who = ready.some(a => a.name === agent) ? agent : ready[0]?.name ?? ""
  useEffect(() => { setQuery(""); setGot(null); setError("") }, [projectKey])

  const decide = async (text: string) => {
    setError(""); setGot(null); setBusy(true)
    try {
      const p = await placeRun(projectKey, text, who)
      setGot(p)
      if (p.mode) onPlaced(p)
    } catch (e: any) { setError(String(e.message ?? e)) }
    setBusy(false)
  }
  const answer = (option: string) => {
    const text = `${query.trim()}\nQ: ${got!.question} A: ${option}`
    setQuery(text); decide(text)
  }

  return (
    <div className="place">
      <div className="fld"><label htmlFor="f-where">Where should it run? Describe it</label>
        <textarea id="f-where" rows={2} value={query} onChange={e => setQuery(e.target.value)}
          placeholder="For example: a quick fix I want to test with my local setup" /></div>
      <div className="placerow">
        <div className="fld"><label htmlFor="f-decider">Decided by</label>
          <select id="f-decider" value={who} onChange={e => setAgent(e.target.value)} disabled={!ready.length}>
            {ready.map(a => <option key={a.name} value={a.name}>{a.label}</option>)}
          </select></div>
        <button className="gbtn" type="button" disabled={busy || !query.trim() || !who} onClick={() => decide(query)}>{busy ? "Deciding…" : "Decide"}</button>
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      {got?.mode && <p className="small" role="status">
        <b>{got.mode === "branch" ? "New branch in this folder" : "Separate worktree"}: <code>{got.branch}</code>.</b> {got.reason} Change anything below, then press Start run.
      </p>}
      {got?.question && <div role="status">
        <p className="small"><b>{got.question}</b> Pick an answer, or add to your description and press Decide.</p>
        <div className="placerow">{got.options.map(o => <button key={o} className="gbtn" type="button" onClick={() => answer(o)}>{o}</button>)}</div>
      </div>}
    </div>
  )
}
