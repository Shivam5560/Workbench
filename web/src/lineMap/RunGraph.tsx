// The run screen's graph: the pipeline as a line (layout.ts), with
// - stage bands from the pipeline's `stage:` labels, each with a done count;
// - an icon per station (from its type, or guessed from its name for agent steps);
// - a signal-box mimic panel: each station a name plate with a lamp; track lit white once a step is done,
//   amber while an agent works on the block ahead, blue while the run is held at your signal;
// - your tasks (gates and inputs) stand behind a signal with the person mark; a train marks every live block;
// - topology or time-scaled x, and a Duration or Cost overlay.
import { useEffect, useLayoutEffect, useRef, useState, type FocusEvent, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react"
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
const MIN_GAP = 112 // drawing units between stages before the graph widens: room for a name plate
const ZOOM_MIN = 0.5, ZOOM_MAX = 2, ZOOM_STEP = 0.1
const PLATE_MAX = 320, CHAR_W = 6.8 // name plates: widest plate, and drawing units per capital letter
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
function bands(st: StationIn[][], xOf: (g: StationIn[]) => number, width = 1000, half: (g: StationIn[]) => number = () => 0): Band[] {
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
    const x0 = prev ? (xOf(prev.groups[prev.groups.length - 1]) + first) / 2 + BAND_GAP / 2 : Math.max(2, Math.min(10, first - half(r.groups[0]) - 8)) // the first plate sits inside
    const x1 = next ? (lastX + xOf(next.groups[0])) / 2 - BAND_GAP / 2 : Math.min(width - 2, Math.max(width - 10, lastX + half(r.groups[r.groups.length - 1]) + 8))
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
  const seen = useRef<Map<string, string> | null>(null), since = useRef(new Map<string, number>())
  const [cardPx, setCardPx] = useState(0)
  const [zoom, setZoom] = useState(1) // 1 = the map at its normal size; the card scrolls when it is wider
  useLayoutEffect(() => {
    const el = box.current
    if (!el || typeof ResizeObserver === "undefined") return
    const ro = new ResizeObserver(([e]) => setCardPx(e.contentRect.width))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  // Zoom works like a map: the box keeps its size, the drawing scales inside it around the box's centre.
  const centre = useRef<[number, number] | null>(null)
  const zoomBy = (d: number) => setZoom(z => {
    const el = box.current
    if (el) centre.current = [(el.scrollLeft + el.clientWidth / 2) / el.scrollWidth, (el.scrollTop + el.clientHeight / 2) / el.scrollHeight]
    return d === 0 ? 1 : Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, +(z + d).toFixed(2)))
  })
  useLayoutEffect(() => {
    const el = box.current, c = centre.current
    if (!el || !c) return
    el.scrollLeft = c[0] * el.scrollWidth - el.clientWidth / 2
    el.scrollTop = c[1] * el.scrollHeight - el.clientHeight / 2
    centre.current = null
  }, [zoom])
  useEffect(() => { // pinch on a trackpad (or Ctrl + wheel) zooms; a plain wheel scrolls as usual
    const el = box.current
    if (!el) return
    const wheel = (e: WheelEvent) => { if (!e.ctrlKey) return; e.preventDefault(); zoomBy(e.deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP) }
    el.addEventListener("wheel", wheel, { passive: false })
    return () => el.removeEventListener("wheel", wheel)
  }, [])
  // drag the drawing to move around it; a drag is not a click on the station under the pointer
  const drag = useRef<{ x: number, y: number, l: number, t: number, moved: boolean } | null>(null)
  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return
    const el = e.currentTarget
    drag.current = { x: e.clientX, y: e.clientY, l: el.scrollLeft, t: el.scrollTop, moved: false }
  }
  const move = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current
    if (!d) return
    const dx = e.clientX - d.x, dy = e.clientY - d.y
    if (!d.moved && Math.hypot(dx, dy) < 4) return
    d.moved = true
    e.currentTarget.scrollLeft = d.l - dx
    e.currentTarget.scrollTop = d.t - dy
  }
  const up = () => { setTimeout(() => { drag.current = null }) }
  const swallow = (e: MouseEvent<HTMLDivElement>) => { if (drag.current?.moved) e.stopPropagation() }
  // Each gap holds the widest full name plate, so names are not cut short; a long pipeline scrolls instead.
  const fullPlate = (s: StationIn) => Math.max(64, Math.min(PLATE_MAX, 31 + s.name.length * CHAR_W))
  const gap = Math.max(MIN_GAP, ...stations.map(fullPlate).map(w => w + 36))
  const minW = 90 + (stages(stations).length - 1) * gap
  const W = Math.max(minW, cardPx ? Math.round(cardPx / PX_PER_UNIT) : 1000) // 1000 until the card is measured
  const xs = mode === "time" ? timeXs(stations, W, gap) : undefined
  const { pos, segments, loops } = layout(stations, W, xs)
  const by = Object.fromEntries(stations.map(s => [s.id, s]))
  const st = stages(stations)
  const bs = bands(st, g => pos[g[0].id].x, W, g => Math.max(...g.map(fullPlate)) / 2)
  const h = H + (bs.length ? BAND_H : 0)
  const baseW = Math.max(cardPx, minW * PX_PER_UNIT) // the drawing's width at 100%
  const boxH = Math.round(baseW * h / W) + 10 // the box keeps this height whatever the zoom (padding included)
  const key = (id: string) => (e: KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect?.(id) }
  }
  const maxCost = Math.max(0.01, ...stations.map(s => s.cost ?? 0))
  // Plates take the room between stages: as wide as the name needs, never wider than the gap allows.
  const sx = [...new Set(stations.map(s => pos[s.id].x))].sort((a, b) => a - b)
  // the room a plate has: up to halfway to the stations on either side
  const roomAt = (x: number) => { const i = sx.indexOf(x), l = i > 0 ? x - sx[i - 1] : Infinity, r = i < sx.length - 1 ? sx[i + 1] - x : Infinity
    return Math.min(l, r) === Infinity ? W : Math.min(l, r) }
  const plate = (s: StationIn) => {
    // every name is shown in full; only time mode squeezes a plate, as a short stretch of time is a short gap
    const w = mode === "time" ? Math.min(Math.max(64, roomAt(pos[s.id].x) - 8), fullPlate(s)) : fullPlate(s)
    const room = Math.floor((w - 31) / CHAR_W + 1e-6) // 9 letters must fit a plate made for 9
    return { w, name: s.name.length > room ? s.name.slice(0, Math.max(1, room - 1)) + "…" : s.name }
  }
  // A station whose state just changed gets "now" for a second: the stamp and the track draw-in play only on a live change, never on load.
  const t = Date.now()
  if (seen.current) for (const s of stations) if (seen.current.get(s.id) !== s.state) since.current.set(s.id, t)
  seen.current = new Map(stations.map(s => [s.id, s.state]))
  const fresh = (id: string) => t - (since.current.get(id) ?? -Infinity) < 1000
  const trains = stations.filter(s => s.state === "run" || s.state === "ask")
  return (
    <div className="rg-wrap">
    <div className="rg-zoom" role="group" aria-label="Zoom the map">
      <button type="button" onClick={() => zoomBy(-ZOOM_STEP)} disabled={zoom <= ZOOM_MIN} aria-label="Zoom out" title="Zoom out">−</button>
      <button type="button" className="pct" onClick={() => zoomBy(0)} aria-label="Reset zoom" title="Back to 100%">{Math.round(zoom * 100)}%</button>
      <button type="button" onClick={() => zoomBy(ZOOM_STEP)} disabled={zoom >= ZOOM_MAX} aria-label="Zoom in" title="Zoom in">+</button>
    </div>
    <div className="rg-scroll" ref={box} style={cardPx ? { height: boxH } : undefined}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={up} onClickCapture={swallow}>
    <svg className="rg" viewBox={`0 0 ${W} ${h}`} style={cardPx || zoom !== 1 ? { width: Math.round(baseW * zoom) } : { width: "100%", minWidth: Math.round(minW * PX_PER_UNIT) }} /* text keeps its size: a narrow card scrolls sideways */ role="group" data-mode={mode}
      aria-label="Stations of the pipeline and where the run is now">
      {bs.map(b => (
        <g key={b.label + b.x} className={"band" + (b.active ? " " + b.active : "")} data-stage={b.label}>
          <rect x={b.x} y={2} width={b.w} height={h - 4} rx={5} />
          <text className="bl" x={b.x + 12} y={h - 12}>{b.w > 60 ? b.label.toUpperCase() : b.label.charAt(0).toUpperCase()}</text>
          {b.w > 120 && <text className="bn" x={b.x + b.w - 12} y={h - 12} textAnchor="end">{b.done}/{b.total}</text>}
          <rect className="bt" x={b.x + 12} y={h - 8} width={Math.max(0, Math.min(60, b.w - 24))} height={2} rx={1} />
          <rect className="bf" x={b.x + 12} y={h - 8} width={Math.max(0, Math.min(60, b.w - 24))} height={2} rx={1} style={{ transform: `scaleX(${b.done / b.total})` }} />
        </g>
      ))}
      {xs && (() => { // time runs from the run's start: a lead-in from the start mark to the first station
        const f = stations[0], p = pos[f.id], state = f.state === "wait" ? "wait" : f.state
        return <g className="origin"><path className={"tk " + state} d={`M50 ${p.y} H${p.x}`} /><rect x={44} y={p.y - 8} width={6} height={16} rx={1} /></g>
      })()}
      <g>
        {segments.map(sg => {
          const a = by[sg.from], b = by[sg.to]
          const state = a.state !== "done" ? "wait" : b.state
          const w = overlay === "cost" && state !== "wait" ? 3 + Math.round(((b.cost ?? 0) / maxCost) * 9) : 7
          const now = a.state === "done" && fresh(sg.from)
          return <path key={sg.from + ">" + sg.to} className={"tk " + state + (human(b) ? " to-you" : "") + (now ? " now" : "")} pathLength={now ? 1 : undefined} d={sg.d} style={{ strokeWidth: w }} />
        })}
      </g>
      {loops.map(l => (
        <g key={"rw" + l.from}>
          <path className={"rw" + (by[l.from].loopOn ? " on" : "")} d={l.d} />
          {l.label && <text className={"rwl" + (by[l.from].loopOn ? " on" : "")} x={(pos[l.from].x + pos[l.to].x) / 2} y={9} textAnchor="middle">SEND BACK</text>}
        </g>
      ))}
      <g>
        {stations.map(s => {
          const { x, y } = pos[s.id], you = human(s), { w, name } = plate(s), l = x - w / 2
          const cls = ["node", you ? "you" : "agent", s.state, s.id === selected && "sel", fresh(s.id) && "now"].filter(Boolean).join(" ")
          return (
            <g key={s.id} className={cls} data-step={s.id} tabIndex={0} role="button"
              aria-label={`${s.no} ${s.name}${you ? ", your task" : ""}`} aria-pressed={s.id === selected}
              onClick={() => onSelect?.(s.id)} onKeyDown={key(s.id)}
              {...(onHover ? {
                onMouseEnter: (e: MouseEvent<SVGGElement>) => onHover(s.id, e.currentTarget), onFocus: (e: FocusEvent<SVGGElement>) => onHover(s.id, e.currentTarget),
                onMouseLeave: () => onHover(null, null), onBlur: () => onHover(null, null),
              } : {})}>
              {you && <g className="sig">{/* your tasks stand behind a signal: blue while the run is held for you */}
                <line x1={l + 10} y1={y - 15} x2={l + 10} y2={y - 33} /><circle className="hd" cx={l + 10} cy={y - 40} r={7} /><circle className="asp" cx={l + 10} cy={y - 40} r={3.6} />
                <g className="mark" transform={`translate(${l + 26} ${y - 40})`}><circle cx={0} cy={-2.6} r={2.8} /><path d="M-5 5.6C-5 1.4 5 1.4 5 5.6Z" /></g>
              </g>}
              <rect className="ping" x={l} y={y - 15} width={w} height={30} rx={3} />
              <rect className="halo" x={l - 5} y={y - 20} width={w + 10} height={40} rx={6} />
              <rect className="c" x={l} y={y - 15} width={w} height={30} rx={3} />
              <circle className="lp" cx={l + 12} cy={y} r={4.5} />
              <text className="n" x={l + 23} y={y + 4.6}>{name.toUpperCase()}</text>
              <text className="s" x={x} y={y + 30} textAnchor="middle">{meta(s, overlay)}</text>
            </g>
          )
        })}
      </g>
      <g className="trains" aria-hidden="true">{/* a lit train sits on every block that is working or waiting for you; it glides to the next one */}
        {trains.map((s, i) => { const { x, y } = pos[s.id], { w } = plate(s); return (
          <g key={i} className={"train " + s.state} style={{ transform: `translate(${x + w / 2 - 46}px, ${y - 31}px)` }}>
            <rect width={44} height={11} rx={5.5} /><text x={22} y={8.6} textAnchor="middle">{s.state === "ask" ? "YOU" : "AGENT"}</text>
          </g>) })}
      </g>
    </svg>
    </div>
    </div>
  )
}
