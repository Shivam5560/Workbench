import type { ReactNode } from "react"
import type { AgentInfo } from "../editor/Inspector"
import type { Conn } from "../home/useHome"
import { useEffect, useState } from "react"
import { AGENT_LABEL, type AgentName } from "../editor/model"
import { alertsOn, askNotifyPermission, setAlertsOn } from "./alerts"
import { savedTheme, setTheme, THEME_LABEL, THEMES, type Theme } from "./theme"
import "./shell.css"

const THEME_ICON: Record<Theme, ReactNode> = {
  light: <><circle cx="8" cy="8" r="2.8" /><path d="M8 1.6v1.6M8 12.8v1.6M1.6 8h1.6M12.8 8h1.6M3.5 3.5l1.1 1.1M11.4 11.4l1.1 1.1M3.5 12.5l1.1-1.1M11.4 4.6l1.1-1.1" /></>,
  dark: <path d="M13.2 9.6A5.6 5.6 0 0 1 6.4 2.8a5.6 5.6 0 1 0 6.8 6.8z" />,
}

export const LINE_NAMES = ["sky", "green", "orange", "brown"] as const
export type LineName = (typeof LINE_NAMES)[number]
export const lineName = (lineIndex: number): LineName => LINE_NAMES[lineIndex % LINE_NAMES.length]

export type Line = { key: string; name: string; lineIndex: number; yourTurn?: boolean }
export type View = "home" | "run" | "hist" | "ed" | "st" | "you"
export type Place = { view: View; key?: string; run?: number } // `run`: open that run, not the line's current one

const ICONS: Record<string, ReactNode> = {
  search: <><circle cx="7" cy="7" r="4.5" /><path d="M10.5 10.5l3 3" /></>,
  map: <><path d="M1.8 11h4l4.4-6h4" /><path d="M1.8 5h3" /><circle cx="8" cy="8" r="1.9" /></>,
  run: <><rect x="1.8" y="2.8" width="12.4" height="10.4" rx="2" /><path d="M4.5 6.5l2 1.5-2 1.5M8 10h3.5" /></>,
  clock: <><circle cx="8" cy="8" r="6" /><path d="M8 4.8V8l2.2 1.5" /></>,
  branch: <><circle cx="4.5" cy="3.5" r="1.7" /><circle cx="4.5" cy="12.5" r="1.7" /><circle cx="11.5" cy="5.5" r="1.7" /><path d="M4.5 5.2v5.6M11.5 7.2c0 2.5-2.5 3-7 3.6" /></>,
  panel: <><rect x="1.8" y="2.3" width="12.4" height="11.4" rx="2" /><path d="M6 2.3v11.4" /></>,
  bell: <><path d="M4 11.5V7a4 4 0 0 1 8 0v4.5l1.2 1.2H2.8z" /><path d="M6.6 14.2a1.5 1.5 0 0 0 2.8 0" /></>,
  bellOff: <><path d="M4 11.5V7a4 4 0 0 1 6.4-3.2M12 6.6v4.9l1.2 1.2H2.8" /><path d="M6.6 14.2a1.5 1.5 0 0 0 2.8 0M2 2l12 12" /></>,
  gear: <><path d="M2.5 4.5h5.7M11.8 4.5h1.7M2.5 11.5h1.7M7.8 11.5h5.7" /><circle cx="10" cy="4.5" r="1.8" /><circle cx="6" cy="11.5" r="1.8" /></>, // sliders: the sun is the theme's
}
// Your task (a gate, an input, a question or permission): the person mark, always in --human.
export const PersonMark = ({ size = 14 }: { size?: number }) => (
  <svg className="person" width={size} height={size} viewBox="-7 -7 14 14" aria-hidden="true">
    <rect x="-6.5" y="-6.5" width="13" height="13" rx="4" /><circle cx="0" cy="-1.6" r="1.9" /><path d="M-3.3 3.9C-3.3 1 3.3 1 3.3 3.9Z" />
  </svg>
)
export const Icon = ({ name }: { name: keyof typeof ICONS }) => (
  <svg className="i" viewBox="0 0 16 16" aria-hidden="true">{ICONS[name]}</svg>
)

const PROJECT_NAV: { view: View; icon: string; label: string }[] = [
  { view: "run", icon: "run", label: "Current run" },
  { view: "hist", icon: "clock", label: "History and audit" },
  { view: "ed", icon: "branch", label: "Pipelines" },
  { view: "st", icon: "gear", label: "Project settings" },
]

// The sidebar's connection line: Workbench itself first, then Claude Code. In the rail only the dot shows.
export function ShellFoot({ conn, agents, agent = "claude-code" }: { conn: Conn; agents: AgentInfo[] | null; agent?: AgentName }) {
  const a = agents?.find(x => x.name === agent)
  const text = conn === "reconnecting" ? "Reconnecting…"
    : conn === "offline" ? "Can't reach Workbench. Is it still running in your terminal?"
    : !agents ? null : a?.available ? `${a.label} connected` : `${a?.label ?? AGENT_LABEL[agent]} not found`
  const [on, setOn] = useState(alertsOn)
  const toggle = () => {
    if (on && askNotifyPermission()) return // alerts start on; the first click grants the browser permission instead of muting
    setAlertsOn(!on); setOn(!on)
  }
  const mute = on ? "Alerts on" : "Alerts muted"
  const [theme, setThemeState] = useState(savedTheme)
  const pick = (t: Theme) => { setTheme(t); setThemeState(t) }
  const ok = conn === "live" && !!a?.available
  return <>
    {text && <div role="status" className={"conn" + (ok ? " ok" : "")} aria-label={text} title={text}><i className={ok ? "" : "off"} aria-hidden="true" /><span>{text}</span></div>}
    <button type="button" className="alerts" aria-pressed={on} aria-label={mute} title={mute} onClick={toggle}><Icon name={on ? "bell" : "bellOff"} /><span>{mute}</span></button>
    <div className="themes" role="radiogroup" aria-label="Theme">
      {THEMES.map(t => (
        <button key={t} type="button" role="radio" aria-checked={theme === t} title={`${THEME_LABEL[t]} theme`} onClick={() => pick(t)}>
          <svg className="i" viewBox="0 0 16 16" aria-hidden="true">{THEME_ICON[t]}</svg><span>{THEME_LABEL[t]}</span>
        </button>
      ))}
    </div>
  </>
}

type Props = { lines: Line[]; current: Place; onNavigate: (to: Place) => void; foot?: ReactNode; limits?: ReactNode; children?: ReactNode
  forYou?: number } // reviews and hand-offs teammates asked of you

// The sidebar folds to its icon rail; the choice is kept per browser (a convenience, so storage may fail).
const RAIL_KEY = "wb.sidebar"
const savedRail = () => { try { return localStorage.getItem(RAIL_KEY) === "rail" } catch { return false } }

export function Shell({ lines, current, onNavigate, foot, limits, children, forYou = 0 }: Props) {
  const project = lines.find(l => l.key === current.key)
  const needYou = lines.filter(l => l.yourTurn).length
  const [rail, setRail] = useState(savedRail)
  const fold = (on: boolean) => { setRail(on); try { localStorage.setItem(RAIL_KEY, on ? "rail" : "full") } catch { /* private window */ } }
  useEffect(() => { // Ctrl/Cmd+B, as in editors; not while typing
    const key = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "b"
        && !(t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)))) {
        e.preventDefault(); setRail(r => { const on = !r; try { localStorage.setItem(RAIL_KEY, on ? "rail" : "full") } catch { /* ignore */ } return on })
      }
    }
    document.addEventListener("keydown", key)
    return () => document.removeEventListener("keydown", key)
  }, [])
  return (
    <div className="wb" data-line={project ? lineName(project.lineIndex) : undefined}>
      <div className={"app" + (rail ? " rail" : "")}>
        <aside className="side">
          <div className="brand">
            <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden="true">{/* the logo: one split-flap cell turned to W (public/favicon.svg is the same mark) */}
              <rect x="1" y="1" width="30" height="30" rx="4" fill="#0B0C0D" />
              <rect x="2.5" y="2.5" width="27" height="13" rx="2.5" fill="#26292d" /><rect x="2.5" y="16.5" width="27" height="13" rx="2.5" fill="#1b1d20" />
              <path d="M6.6 8.4 L11 23.6 L16 12.6 L21 23.6 L25.4 8.4" fill="none" stroke="#F4EFE6" strokeWidth="3.3" />
              <rect x="1" y="15.4" width="30" height="1.2" fill="#000" />
              <rect x="1" y="14.6" width="2.2" height="2.8" rx=".6" fill="#55595e" /><rect x="28.8" y="14.6" width="2.2" height="2.8" rx=".6" fill="#55595e" />
            </svg>
            <div><b>Workbench</b><small>Local · this machine</small></div>
          </div>
          <div className="search"><Icon name="search" /><span>Search</span><kbd>Ctrl</kbd><kbd>K</kbd></div>
          <button className={"nav" + (current.view === "home" ? " on" : "")} type="button" onClick={() => onNavigate({ view: "home" })}
            aria-current={current.view === "home" ? "page" : undefined} title="All lines">
            <Icon name="map" /><span>All lines</span>
            <b className={"pill red" + (needYou ? "" : " off")} aria-hidden={!needYou}>{needYou}</b>
          </button>
          <button className={"nav" + (current.view === "you" ? " on" : "")} type="button" onClick={() => onNavigate({ view: "you" })}
            aria-current={current.view === "you" ? "page" : undefined} title="For you: reviews and hand-offs from teammates">
            <PersonMark /><span>For you</span>
            <b className={"pill you" + (forYou ? "" : " off")} aria-label={forYou ? `${forYou} waiting` : undefined} aria-hidden={!forYou}>{forYou}</b>
          </button>
          {needYou > 0 && <>
            <div className="grp need">Needs you <b>{needYou}</b></div>
            {lines.filter(l => l.yourTurn).map(l => (
              <button key={"need" + l.key} className="nav needrow" type="button" onClick={() => onNavigate({ view: "run", key: l.key })} title={`${l.name}: your task is waiting`}>
                <PersonMark /><span>{l.name}</span>
              </button>
            ))}
          </>}
          {lines.length > 0 && <div className="grp">Lines</div>}
          {lines.map(l => {
            const on = l.key === current.key && current.view === "run"
            return (
              <button key={l.key} className={"nav" + (on ? " on" : "")} type="button" data-line={lineName(l.lineIndex)}
                onClick={() => onNavigate({ view: "run", key: l.key })} title={l.name}>
                <i className="bullet">{l.name.charAt(0).toUpperCase()}</i><span>{l.name}</span>
                <b className={"pill red" + (l.yourTurn ? "" : " off")} aria-hidden={!l.yourTurn}>Your turn</b>
              </button>
            )
          })}
          {project && <>
            <div className="grp" style={{ marginTop: 8 }}>{project.name}</div>
            {PROJECT_NAV.map(n => {
              const on = current.view === n.view
              return (
                <button key={n.view} className={"nav" + (on ? " on" : "")} type="button" title={n.label}
                  aria-current={on ? "page" : undefined} onClick={() => onNavigate({ view: n.view, key: project.key })}>
                  <Icon name={n.icon} /><span>{n.label}</span>
                </button>
              )
            })}
          </>}
          {limits}
          <button className="nav fold" type="button" aria-expanded={!rail} aria-label={rail ? "Expand sidebar" : "Collapse sidebar"}
            title={rail ? "Expand sidebar (Ctrl+B)" : "Collapse sidebar (Ctrl+B)"} onClick={() => fold(!rail)}>
            <Icon name="panel" /><span>Collapse sidebar</span><kbd>Ctrl B</kbd>
          </button>
          <div className="foot">{foot}</div>
        </aside>
        <main className="main">{children}</main>
      </div>
    </div>
  )
}
