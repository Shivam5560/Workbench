import { useEffect, useState } from "react"
import { flushSync } from "react-dom"
import { getAgents, getInbox, getProjects, type Project, type TeamRequest } from "./api"
import { ForYou } from "./team/ForYou"
import { ConfirmBar } from "./editor/ConfirmBar"
import { EditorView } from "./editor/EditorView"
import type { AgentInfo } from "./editor/Inspector"
import { HistoryView } from "./history/HistoryView"
import { HomeView } from "./home/HomeView"
import { ProjectPage } from "./home/ProjectPage"
import { SettingsView } from "./settings/SettingsView"
import { useHome } from "./home/useHome"
import { RunView } from "./run/RunView"
import { Shell, ShellFoot, lineName, type Place } from "./shell/Shell"
import { Limits } from "./run/Limits"
import { Toast } from "./shell/Toast"
import { useAlerts } from "./shell/useAlerts"
import { useTabAlert } from "./shell/useTabAlert"

// The chosen run lives in sessionStorage, so this tab returns to it after a reload or a new launch URL.
const RUN = "workbench.run"
type Chosen = { id: number; key: string }
type Page = "home" | "run" | "hist" | "proj" | "st" | "you"
const saved = (): Chosen | null => { try { return JSON.parse(sessionStorage.getItem(RUN) ?? "null") } catch { return null } }
const noop = () => {} // home already knows which lines need you

// A plain state switch: All lines until a place is chosen; EditorView while a pipeline is open.
export function App() {
  const { home, conn, tick, refresh } = useHome()
  const [projects, setProjects] = useState<Project[]>([])
  const [agents, setAgents] = useState<AgentInfo[] | null>(null)
  const [run, setRun] = useState<Chosen | null>(saved)
  const [page, setPage] = useState<Page>(run ? "run" : "home")
  const [selected, setSelected] = useState<string | null>(run?.key ?? null)
  const [error, setError] = useState("")
  const [loaded, setLoaded] = useState(false)
  const [editing, setEditing] = useState<{ key: string; file: string | null } | null>(null)
  const [dirty, setDirty] = useState(false)
  const [pending, setPending] = useState<Place | null>(null) // a navigation held back by unsaved edits

  useEffect(() => {
    getProjects().then(list => { // most recently opened first
      setProjects(list)
      setLoaded(true)
      setSelected(s => s ?? list[0]?.key ?? null)
    }).catch(e => setError(String(e.message ?? e)))
  }, [])
  useEffect(() => { if (conn === "live") getAgents().then(setAgents).catch(() => setAgents(null)) }, [conn])
  useEffect(() => { if (!dirty) setPending(null) }, [dirty]) // the same for the leave-the-editor bar
  // reviews and hand-offs from teammates, across projects with a shared database
  const [inbox, setInbox] = useState<TeamRequest[] | null>(null)
  const [inboxError, setInboxError] = useState("")
  const loadInbox = () => getInbox().then(r => { setInbox(r); setInboxError("") }, e => setInboxError(String(e?.message ?? e)))
  useEffect(() => {
    if (conn !== "live") return
    loadInbox()
    const t = setInterval(loadInbox, 15000)
    return () => clearInterval(t)
  }, [conn])

  const choose = (id: number, key: string) => {
    sessionStorage.setItem(RUN, JSON.stringify({ id, key }))
    setRun({ id, key }); setSelected(key); setPage("run")
  }
  // Page changes cross-fade where the browser has view transitions; the shell stays put (shell.css).
  const go = (p: Place) => {
    const doc = document as Document & { startViewTransition?: (f: () => void) => unknown }
    if (doc.startViewTransition && !matchMedia("(prefers-reduced-motion: reduce)").matches) doc.startViewTransition(() => flushSync(() => goNow(p)))
    else goNow(p)
  }
  const goNow = (p: Place) => {
    setEditing(null); setDirty(false); setPending(null)
    const key = p.key ?? selected
    if (p.key) setSelected(p.key)
    if (p.view === "run") {
      const id = p.run ?? home?.lines.find(l => l.key === key)?.run?.id ?? (run?.key === key ? run.id : undefined)
      if (id != null && key) choose(id, key)
      else setPage("proj") // a line with no run opens its project page
    } else setPage(p.view === "home" || p.view === "hist" || p.view === "st" || p.view === "you" ? p.view : "proj")
    if (p.view === "you") loadInbox()
  }
  const navigate = (p: Place) => (editing && dirty ? setPending(p) : go(p))
  const openEditor = (key: string, file: string | null) => { setSelected(key); setEditing({ key, file }) }

  const askKeys = new Set(home?.lines.filter(l => l.run?.ask).map(l => l.key))
  const lines = projects.map(p => ({ key: p.key, name: p.name, lineIndex: p.line_index, yourTurn: askKeys.has(p.key) }))
  const find = (key: string | null | undefined) => projects.find(p => p.key === key)
  const runProject = run && find(run.key)
  const editProject = editing && find(editing.key)
  const project = find(selected)
  const showHist = page === "hist" && project, showProj = page === "proj" && project, showSt = page === "st" && project
  const current: Place = { view: editProject || showProj ? "ed" : page === "you" ? "you" : showSt ? "st" : showHist ? "hist" : page === "run" && runProject ? "run" : "home",
    key: page === "home" && !editProject ? undefined : selected ?? undefined }

  const onRunView = page === "run" && !!runProject && !editProject
  // plan limits for the agents in view: the open run's steps, else the picked project's pipelines, else every line's
  const [runAgents, setRunAgents] = useState<string[]>([])
  const pipelineAgents = (ls = home?.lines ?? []) => [...new Set(ls.flatMap(l => l.pipelines.flatMap(p => p.agents ?? [p.agent ?? l.agent])))]
  const limitAgents = onRunView ? runAgents
    : selected && page !== "home" ? pipelineAgents(home?.lines.filter(l => l.key === selected)) : pipelineAgents()
  const { toast, review } = useAlerts({ lines: home?.lines, onRunView, openRun: (key, id) => navigate({ view: "run", key, run: id }) })
  useTabAlert(askKeys.size, onRunView && run ? `${home?.lines.find(l => l.key === run.key)?.run?.status === "done" ? "Done · " : ""}Run ${run.id} · Workbench` : "Workbench")

  return (
    <Shell lines={lines} current={current} onNavigate={navigate} foot={<ShellFoot conn={conn} agents={agents} agent={home?.lines.find(l => l.key === selected)?.agent} />}
      limits={<Limits agents={limitAgents} />} forYou={inbox?.filter(r => r.status === "open").length ?? 0}>
      <Toast toast={toast} onReview={review} />
      {error && <p className="err" role="alert">{error}</p>}
      {pending && <ConfirmBar message="You have unsaved changes." onDiscard={() => go(pending)} onKeep={() => setPending(null)} />}
      {editProject
        ? <EditorView key={editProject.key + ":" + editing!.file} projectKey={editProject.key} projectName={editProject.name} file={editing!.file} defaultAgent={home?.lines.find(l => l.key === editProject.key)?.agent}
            lineColor={lineName(editProject.line_index)} onDirtyChange={setDirty} onClose={() => navigate({ view: "ed", key: editProject.key })} />
        : page === "you"
        ? <ForYou requests={inbox} error={inboxError} onChange={loadInbox} onOpenRun={(key, id) => { loadInbox(); choose(id, key) }} />
        : showHist
        ? <HistoryView key={showHist.key} project={showHist} tick={tick} onOpenRun={id => choose(id, showHist.key)} />
        : showSt
        ? <SettingsView key={showSt.key} project={showSt} onAgentChange={() => refresh()} />
        : showProj
        ? <ProjectPage key={showProj.key} project={showProj} tick={tick} onStarted={choose} onEdit={openEditor} />
        : page === "run" && run && (runProject || !loaded)
        ? runProject && <RunView key={run.id} runId={run.id} project={runProject} onYourTurn={noop} onAgents={setRunAgents}
            onOpenRun={id => choose(id, run.key)} />
        : home && <HomeView home={home}
            onOpenRun={(key, id) => choose(id, key)}
            onOpenProject={key => { setSelected(key); setPage("proj") }}
            onCreatePipeline={key => openEditor(key, null)}
            onOpened={p => { setProjects(ps => [p, ...ps.filter(x => x.key !== p.key)]); setSelected(p.key); refresh() }} />}
    </Shell>
  )
}
