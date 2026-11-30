// The run screen's graph: the pipeline as a line (layout.ts), with
// - stage bands from the pipeline's `stage:` labels, each with a done count;
// - an icon per station (from its type, or guessed from its name for agent steps);
// - your tasks (gates and inputs) as blue rounded squares with the person mark, agents as lime circles;
// - a flowing track into whatever is running (lime) or waiting for you (blue);
// - topology or time-scaled x, and a Duration or Cost overlay.
import { useLayoutEffect, useRef, useState, type FocusEvent, type KeyboardEvent, type MouseEvent } from "react"
import { layout, stages, timeXs, type StationIn } from "./layout"
import "./runGraph.css"

export type GraphLayout = "topology" | "time"
export type Overlay = "none" | "duration" | "cost"

type Props = {
  stations: StationIn[]
  selected?: string | null
  onSelect?: (id: string) => void
  onHover?: (id: string | null, el: SVGGElement | null) => void
  mode?: GraphLayout
  overlay?: Overlay
}

const H = 206, BAND_H = 28

// Icons drawn in a 12 x 12 box centred on the station (stroked, never filled).
const ICON = {
  fetch: "M0 -5V2.5M-3 -0.5L0 2.5L3 -0.5M-4.5 5H4.5",
  doc: "M-3.5 -5H3.5V5H-3.5ZM-1.5 -2H1.5M-1.5 1H1.5",
  scan: "M1.8 1.8L4.8 4.8M-1 -4.6A3.6 3.6 0 1 0 -1 2.6A3.6 3.6 0 1 0 -1 -4.6",
  code: "M-2 -4L-5.5 0L-2 4M2 -4L5.5 0L2 4",
  test: "M-1.8 -5V-1.2L-4.6 4.6H4.6L1.8 -1.2V-5M-3 -5H3",
  check: "M-4.2 0.2L-1.3 3.1L4.2 -2.9",
  review: "M-5.3 0C-2.9 -4 2.9 -4 5.3 0C2.9 4 -2.9 4 -5.3 0ZM0 -1.5A1.5 1.5 0 1 0 0 1.5A1.5 1.5 0 1 0 0 -1.5",
  ship: "M-4 4L4 -4M-1 -4H4V1",
  spark: "M0 -5.2L1.3 -1.3L5.2 0L1.3 1.3L0 5.2L-1.3 1.3L-5.2 0L-1.3 -1.3Z",
  fail: "M0 -4.5V1.2M0 4V4.3",
} as const

const GUESS: [RegExp, keyof typeof ICON][] = [
  [/test|\bqa\b/i, "test"],
  [/review|audit|inspect|lint/i, "review"],
  [/fetch|ticket|download|import|pull|read/i, "fetch"],
  [/spec|doc|plan|design|write up|summar/i, "doc"],
  [/scan|search|impact|analy|research|investigat/i, "scan"],
  [/implement|code|build|fix|refactor|change|edit/i, "code"],
  [/\bmr\b|\bpr\b|merge|deploy|ship|release|publish|open/i, "ship"],
]
export function iconFor(s: Pick<StationIn, "type" | "name">): keyof typeof ICON {
  if (s.type === "check") return "check"
  if (s.type === "action") return "ship"
  return GUESS.find(([re]) => re.test(s.name))?.[1] ?? "spark"
}

const human = (s: StationIn) => s.type === "gate" || s.type === "input"
const BAND_GAP = 12 // drawing units of clear space between stage bands
const PX_PER_UNIT = 1.08 // screen px per drawing unit: the text size the run graph is drawn for
const MIN_GAP = 90 // drawing units between stages before the graph widens
const fmtT = (secs: number) => { const s = Math.max(0, Math.round(secs)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}` }

function meta(s: StationIn, overlay: Overlay): string {
  if (s.state === "ask" || s.state === "failed" || s.state === "run" || overlay === "none") return s.sub
  if (s.state === "wait") return overlay === "duration" ? "" : s.sub
  if (overlay === "duration") return human(s) ? (s.sub || "you") : fmtT(s.secs ?? 0)
  if (s.cost) return "$" + s.cost.toFixed(2)
  if (human(s)) return s.type === "input" ? "Submitted" : s.sub
  return s.tokens ? (s.tokens / 1000).toFixed(1) + "k tok" : "$0.00"
}

type Band = { x: number; w: number; label: string; done: number; total: number; active: "" | "run" | "ask" }

// Consecutive stage groups with the same `stage` make one band, split halfway between neighbouring stations.
function bands(st: StationIn[][], xOf: (g: StationIn[]) => number, width = 1000): Band[] {
  const runs: { name: string; groups: StationIn[][] }[] = []
  for (const g of st) {
    const name = g[0].stage ?? ""
    const last = runs[runs.length - 1]
    if (last && last.name === name) last.groups.push(g)
    else runs.push({ name, groups: [g] })
  }
  if (!runs.some(r => r.name)) return []
  const out: Band[] = []
  runs.forEach((r, i) => {
    if (!r.name) return
    const first = xOf(r.groups[0]), lastX = xOf(r.groups[r.groups.length - 1])
    const prev = runs[i - 1], next = runs[i + 1]
    const x0 = prev ? (xOf(prev.groups[prev.groups.length - 1]) + first) / 2 + BAND_GAP / 2 : 10
    const x1 = next ? (lastX + xOf(next.groups[0])) / 2 - BAND_GAP / 2 : width - 10
    const members = r.groups.flat()
    const active = members.some(s => s.state === "ask") ? "ask" : members.some(s => s.state === "run") ? "run" : ""
    out.push({ x: x0, w: x1 - x0, label: r.name, done: members.filter(s => s.state === "done").length, total: members.length, active })
  })
  return out
}

export function RunGraph({ stations, selected, onSelect, onHover, mode = "topology", overlay = "none" }: Props) {
  // The drawing fills the card: its width in drawing units follows the card, so text keeps one size and wider
  // cards give stations more room. A pipeline that needs more room than the card has scrolls sideways.
  const box = useRef<HTMLDivElement>(null)
  const [cardPx, setCardPx] = useState(0)
  useLayoutEffect(() => {
    const el = box.current
    if (!el || typeof ResizeObserver === "undefined") return
    const ro = new ResizeObserver(([e]) => setCardPx(e.contentRect.width))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const minW = 90 + (stages(stations).length - 1) * MIN_GAP
  const W = Math.max(minW, cardPx ? Math.round(cardPx / PX_PER_UNIT) : 1000) // 1000 until the card is measured
  const xs = mode === "time" ? timeXs(stations, W) : undefined
  const { pos, segments, loops } = layout(stations, W, xs)
  const by = Object.fromEntries(stations.map(s => [s.id, s]))
  const st = stages(stations)
  const bs = bands(st, g => pos[g[0].id].x, W)
  const h = H + (bs.length ? BAND_H : 0)
  const key = (id: string) => (e: KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect?.(id) }
  }
  const maxCost = Math.max(0.01, ...stations.map(s => s.cost ?? 0))
  // Labels never overlap: a main-line label that would crowd the one before it drops a row (never two in a row).
  const drop = new Set<string>()
  let lastX = -1e9, dropped = false
  for (const s of stations) {
    const p = pos[s.id]
    if (p.labelAbove || p.y !== 96) continue
    dropped = p.x - lastX < 112 && !dropped
    if (dropped) drop.add(s.id)
    lastX = p.x
  }
  return (
    <div className="rg-scroll" ref={box}>
    <svg className="rg" viewBox={`0 0 ${W} ${h}`} style={{ width: "100%", minWidth: Math.round(minW * PX_PER_UNIT * 0.85) }} /* narrow cards shrink text to 85% before scrolling */ role="group" data-mode={mode}
      aria-label="Stations of the pipeline and where the run is now">
      {bs.map(b => (
        <g key={b.label + b.x} className={"band" + (b.active ? " " + b.active : "")} data-stage={b.label}>
          <rect x={b.x} y={2} width={b.w} height={h - 4} rx={10} />
          <text className="bl" x={b.x + 10} y={h - 12}>{b.w > 120 ? `${b.label.toUpperCase()}  ${b.done}/${b.total}` : b.w > 60 ? b.label.toUpperCase() : b.label.charAt(0).toUpperCase()}</text>
          <rect className="bt" x={b.x + 10} y={h - 8} width={Math.max(0, Math.min(60, b.w - 20))} height={2} rx={1} />
          <rect className="bf" x={b.x + 10} y={h - 8} width={Math.max(0, Math.min(60, b.w - 20)) * (b.done / b.total)} height={2} rx={1} />
        </g>
      ))}
      {xs && (() => { // time runs from the run's start: a lead-in from the start mark to the first station
        const f = stations[0], p = pos[f.id], state = f.state === "wait" ? "wait" : f.state
        return <g className="origin"><path className={"tk " + state} d={`M50 ${p.y} H${p.x}`} style={{ strokeWidth: 4 }} /><circle cx={50} cy={p.y} r={4} /></g>
      })()}
      <g>
        {segments.map(sg => {
          const a = by[sg.from], b = by[sg.to]
          const state = a.state !== "done" ? "wait" : b.state
          const w = overlay === "cost" && state !== "wait" ? 3 + Math.round(((b.cost ?? 0) / maxCost) * 9) : 4
          return <path key={sg.from + ">" + sg.to} className={"tk " + state + (human(b) ? " to-you" : "")} d={sg.d} style={{ strokeWidth: w }} />
        })}
      </g>
      {loops.map(l => (
        <g key={"rw" + l.from}>
          <path className={"rw" + (by[l.from].loopOn ? " on" : "")} d={l.d} />
          {l.label && <text className={"rwl" + (by[l.from].loopOn ? " on" : "")} x={(pos[l.from].x + pos[l.to].x) / 2} y={9} textAnchor="middle">Send back loop</text>}
        </g>
      ))}
      <g>
        {stations.map(s => {
          const { x, y, labelAbove } = pos[s.id], you = human(s), ly = (labelAbove ? y - 38 : y + 38) + (drop.has(s.id) ? 30 : 0)
          const big = s.state === "ask" ? 4 : 0
          const cls = ["node", you ? "you" : "agent", s.state, s.id === selected && "sel"].filter(Boolean).join(" ")
          return (
            <g key={s.id} className={cls} data-step={s.id} tabIndex={0} role="button"
              aria-label={`${s.no} ${s.name}${you ? ", your task" : ""}`} aria-pressed={s.id === selected}
              onClick={() => onSelect?.(s.id)} onKeyDown={key(s.id)}
              {...(onHover ? {
                onMouseEnter: (e: MouseEvent<SVGGElement>) => onHover(s.id, e.currentTarget), onFocus: (e: FocusEvent<SVGGElement>) => onHover(s.id, e.currentTarget),
                onMouseLeave: () => onHover(null, null), onBlur: () => onHover(null, null),
              } : {})}>
              {you ? <>
                <rect className="ping" x={x - 14} y={y - 14} width={28} height={28} rx={8} />
                <rect className="halo" x={x - 20 - big} y={y - 20 - big} width={40 + 2 * big} height={40 + 2 * big} rx={12} />
                <rect className="c" x={x - 14 - big} y={y - 14 - big} width={28 + 2 * big} height={28 + 2 * big} rx={8} />
                <g className="mark" transform={`translate(${x} ${y})`}>
                  <circle cx={0} cy={-3.2} r={3.4} /><path d="M-6.2 7.2C-6.2 1.8 6.2 1.8 6.2 7.2Z" />
                </g>
              </> : <>
                <circle className="ping" cx={x} cy={y} r={14} />
                <circle className="halo" cx={x} cy={y} r={20} />
                <circle className="c" cx={x} cy={y} r={14} />
                <path className="ic" d={s.state === "failed" ? ICON.fail : ICON[iconFor(s)]} transform={`translate(${x} ${y}) scale(1.15)`} />
              </>}
              <text className="n" x={x} y={ly} textAnchor="middle">{s.name}</text>
              <text className="s" x={x} y={ly + 15} textAnchor="middle">{meta(s, overlay)}</text>
            </g>
          )
        })}
      </g>
    </svg>
    </div>
  )
}
