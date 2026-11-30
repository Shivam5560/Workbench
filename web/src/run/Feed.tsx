import { useLayoutEffect, useRef, type ReactNode } from "react"
import { agentName, type FeedItem, type RunUI, type Step } from "./reducer"

// The prototype's tool icons (docs/spec/design/line-map.html symbols i-read, i-edit, ...).
const PATHS: Record<string, ReactNode> = {
  read: <><path d="M4 1.8h5l3 3v9.4H4z" /><path d="M9 1.8v3h3M6 8h4M6 10.5h4" /></>,
  edit: <><path d="M10.5 2.5l3 3-8 8H2.5v-3z" /><path d="M9 4l3 3" /></>,
  add: <><path d="M4 1.8h5l3 3v9.4H4z" /><path d="M8 7.5v4M6 9.5h4" /></>,
  find: <><circle cx="7" cy="7" r="4.5" /><path d="M10.5 10.5l3.5 3.5" /></>,
  run: <><rect x="1.8" y="2.8" width="12.4" height="10.4" rx="2" /><path d="M4.5 6.5l2 1.5-2 1.5M8 10h3.5" /></>,
  think: <path d="M3 7.5a5 4.5 0 1 1 3 4.1L3 13.5l.8-2.8A4.4 4.4 0 0 1 3 7.5z" />,
  check: <path d="M3.5 8.5l3 3 6-7" />,
}
export const Ico = ({ n }: { n: string }) => <svg className="i" viewBox="0 0 16 16" aria-hidden="true">{PATHS[n]}</svg>

const ICON_BY_VERB: [RegExp, string][] = [
  [/^read/i, "read"], [/^edit/i, "edit"], [/^(creat|sav|download|wr)/i, "add"], [/^search|^grep|^glob|^find/i, "find"],
  [/^finish/i, "check"],
]
const toolIcon = (verb = "") => ICON_BY_VERB.find(([re]) => re.test(verb))?.[1] ?? "run"

export const Diff = ({ d }: { d: [number, number] }) => (
  <span className="diff"><span className="a">+{d[0]}</span> <span className="d">−{d[1]}</span></span>
)

function Row({ e, by, inPanel }: { e: FeedItem; by: Record<string, Step>; inPanel: boolean }) {
  const s = e.step ? by[e.step] : undefined
  const who = s && !inPanel ? <span className="who">{s.no} {s.name}</span> : null
  if (e.kind === "me") return <li className={"me" + (e.held ? " held" : "")}><div className="bub"><small>You → {e.to}{e.held && " · held until you answer"}</small>{e.text}</div></li>
  if (e.kind === "reply") return (
    <li className="reply"><span className="ic">{s?.no}</span>
      <div className="rb"><small>{agentName(s?.agent ?? null)}{s ? ` · ${s.name}` : ""}</small>{e.text}</div></li>
  )
  if (e.kind === "ms") return <li className={"ms" + (e.ok ? " okay" : " bad")}><span className="ic"><Ico n="check" /></span><span className="tx">{e.text}</span>{who}</li>
  if (e.kind === "think") return <li className="think"><span className="ic"><Ico n="think" /></span><span className="tx">{e.text}</span>{who}</li>
  return (
    <li><span className="ic"><Ico n={toolIcon(e.verb)} /></span>
      <span className="tx"><b>{e.verb}</b> {e.target && <code>{e.target}</code>}{e.diff && <Diff d={e.diff} />}{typeof e.meta === "string" && e.meta && ` · ${e.meta}`}</span>{who}</li>
  )
}

export function FeedList({ items, steps, inPanel = false }: { items: FeedItem[]; steps: Step[]; inPanel?: boolean }) {
  const by = Object.fromEntries(steps.map(s => [s.id, s]))
  // scrolls back through history; a new row keeps you at the bottom only if you were already there
  const ref = useRef<HTMLOListElement>(null), atEnd = useRef(true)
  const last = items[items.length - 1]?.id
  useLayoutEffect(() => { const el = ref.current; if (el && atEnd.current) el.scrollTop = el.scrollHeight }, [last])
  return <ol className="feed" ref={ref} onScroll={e => { const el = e.currentTarget; atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40 }}>
    {items.map(e => <Row key={e.id} e={e} by={by} inPanel={inPanel} />)}</ol>
}

const SHOWN = 500 // the main feed keeps its newest rows; a step's full transcript is in its panel

export function Feed({ state, filter, onFilter }: { state: RunUI; filter: string; onFilter: (id: string) => void }) {
  const live = state.steps.filter(s => s.status === "run" || s.status === "ask")
  const ids = [...new Set([...live.map(s => s.id), ...(filter !== "all" ? [filter] : [])])]
  const items = state.feed.filter(e => filter === "all" || e.step === filter).slice(-SHOWN)
  return <>
    <div className="filters">
      <button type="button" aria-pressed={filter === "all"} onClick={() => onFilter("all")}>All steps</button>
      {ids.map(id => {
        const s = state.steps.find(x => x.id === id)!
        return <button key={id} type="button" aria-pressed={filter === id} onClick={() => onFilter(id)}><i className="dotb">{s.no}</i>{s.name}</button>
      })}
    </div>
    <FeedList items={items} steps={state.steps} />
  </>
}
