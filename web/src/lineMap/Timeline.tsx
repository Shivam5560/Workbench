// The run's timeline as a railway train graph (Marey chart): stations down the side, time along the bottom.
// Each stretch of work is a bar on its station's row; the run's line drops to the next station when work moves on,
// climbs back up on a send-back, splits for parallel steps, and a wait for you is a long blue bar.
import { useLayoutEffect, useRef, useState } from "react"
import type { Span } from "../run/reducer"
import "./timeline.css"

export type TimelineRow = { id: string; name: string; you: boolean; spans: Span[] }
type Props = { rows: TimelineRow[]; startedAt: number; now: number; sentBack: number; selected?: string | null; onSelect?: (id: string) => void }

const LEFT = 150, RIGHT = 28, TOP = 22, BOTTOM = 34, ROW = 34
const fmtM = (secs: number) => secs < 60 ? `${Math.round(secs)}s` : secs < 3600 ? `${Math.round(secs / 60)} min` : `${(secs / 3600).toFixed(1)} h`
const STEPS = [10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200]
const tickLabel = (s: number) => s === 0 ? "0" : s < 60 ? `${s}s` : s < 3600 ? `${s / 60}m` : `${s / 3600}h`

export function Timeline({ rows, startedAt, now, sentBack, selected, onSelect }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(900)
  useLayoutEffect(() => {
    const el = box.current
    if (!el || typeof ResizeObserver === "undefined") return
    const ro = new ResizeObserver(([e]) => setW(Math.max(640, e.contentRect.width)))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const total = Math.max(30, now - startedAt)
  const x = (ts: number) => LEFT + ((ts - startedAt) / total) * (w - LEFT - RIGHT)
  const h = TOP + BOTTOM + Math.max(1, rows.length - 1) * ROW
  const y = (i: number) => TOP + i * ROW
  const all = rows.flatMap((r, i) => r.spans.map(sp => ({ ...sp, i, b: sp.b ?? now })))
  const sum = (k: Span["k"]) => all.filter(s => s.k === k).reduce((a, s) => a + (s.b - s.a), 0)
  // where the run went next: every stretch starts from the stretch that ended last before it (on another row)
  const links = all.map(s => {
    const prev = all.filter(p => p.i !== s.i && p.b <= s.a + 0.5).sort((p, q) => q.b - p.b)[0]
    return prev && { from: prev, to: s }
  }).filter(Boolean) as { from: typeof all[0]; to: typeof all[0] }[]
  const tick = STEPS.find(t => total / t <= 8) ?? 7200
  const ticks = Array.from({ length: Math.floor(total / tick) + 1 }, (_, k) => k * tick)
  return (
    <div className="tl">
      <div className="tl-figs">
        <div><b className="num">{fmtM(total)}</b><span>Run time</span></div>
        <div><b className="num run">{fmtM(sum("run"))}</b><span>Agents working (parallel counted per step)</span></div>
        <div><b className="num ask">{fmtM(sum("ask"))}</b><span>Waiting for you</span></div>
        <div><b className={"num" + (sentBack ? " bad" : "")}>{sentBack}</b><span>Sent back</span></div>
      </div>
      <div className="tl-box" ref={box}>
        <svg width={w} height={h} role="group" aria-label="Timeline of the run: each step's work and waits over time">
          {ticks.map(t => <g key={t} className="tl-tick"><line x1={x(startedAt + t)} x2={x(startedAt + t)} y1={TOP - 10} y2={h - BOTTOM + 8} /><text x={x(startedAt + t)} y={h - 10} textAnchor="middle">{tickLabel(t)}</text></g>)}
          {rows.map((r, i) => (
            <g key={r.id} className={"tl-row" + (r.you ? " you" : "") + (r.id === selected ? " sel" : "")} role="button" tabIndex={0} aria-label={r.name} aria-pressed={r.id === selected}
              onClick={() => onSelect?.(r.id)} onKeyDown={e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect?.(r.id) } }}>
              <rect className="hit" x={0} y={y(i) - ROW / 2} width={w} height={ROW} />
              <line className="rule" x1={LEFT} x2={w - RIGHT} y1={y(i)} y2={y(i)} />
              <text className="nm" x={LEFT - 14} y={y(i) + 4} textAnchor="end">{r.name.length > 22 ? r.name.slice(0, 21) + "…" : r.name}</text>
            </g>
          ))}
          {links.map((l, k) => {
            const back = l.to.i < l.from.i, idle = l.to.a - l.from.b > total / 400
            return <g key={k}>
              {idle && <line className="tl-idle" x1={x(l.from.b)} x2={x(l.to.a)} y1={y(l.from.i)} y2={y(l.from.i)} />}
              <line className={"tl-link" + (back ? " back" : "")} x1={x(l.to.a)} x2={x(l.to.a)} y1={y(l.from.i)} y2={y(l.to.i)} />
            </g>
          })}
          {all.map((s, k) => {
            const live = rows[s.i].spans.find(p => p.a === s.a)?.b === null
            const cls = s.k === "ask" ? "ask" : live ? "run" : s.end === "failed" ? "failed" : s.end === "wait" ? "stopped" : "done"
            return <g key={k}>
              <line className={"tl-bar " + cls} x1={x(s.a)} x2={Math.max(x(s.a) + 3, x(s.b))} y1={y(s.i)} y2={y(s.i)} />
              {s.end === "failed" && <circle className="tl-fail" cx={x(s.b)} cy={y(s.i)} r={6} />}
            </g>
          })}
          <g className="tl-now"><line x1={x(now)} x2={x(now)} y1={TOP - 14} y2={h - BOTTOM + 8} /><text x={x(now)} y={TOP - 16} textAnchor={x(now) > w - 50 ? "end" : "middle"}>now</text></g>
        </svg>
      </div>
    </div>
  )
}
