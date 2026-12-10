import type { CSSProperties, FocusEvent, KeyboardEvent, MouseEvent } from "react"
import { layout, stages as stagesOf, type StationIn } from "./layout"
import type { LineName } from "../shell/Shell"
import "./lineMap.css"

type Props = {
  stations: StationIn[]
  lineColor: LineName
  selected?: string | null
  onSelect?: (id: string) => void
  // Edit mode: plain tracks, ink send-back loops, nothing animates, a "+" between stages.
  // Fires on mouseenter/focus with the station, and on mouseleave/blur with null. Not used in edit mode.
  onHover?: (id: string | null, el: SVGGElement | null) => void
  edit?: { onInsert: (afterStage: number) => void }
}

// Inner marks in place of the number; filled so they take the number's colour (.no).
const GLYPH: Partial<Record<StationIn["type"], (x: number, y: number) => JSX.Element>> = {
  check: (x, y) => <g className="glyph no" data-kind="check"><text x={x} y={y + 5} textAnchor="middle">$</text></g>,
  action: (x, y) => <g className="glyph no" data-kind="action"><path d={`M${x - 6} ${y - 1.5}H${x + 1}V${y - 5}L${x + 7} ${y}L${x + 1} ${y + 5}V${y + 1.5}H${x - 6}Z`} /></g>,
  input: (x, y) => <g className="glyph no" data-kind="input"><rect x={x - 6} y={y - 5} width={12} height={2} rx={1} /><rect x={x - 6} y={y - 1} width={12} height={2} rx={1} /><rect x={x - 6} y={y + 3} width={8} height={2} rx={1} /></g>,
}

// The editor map draws at a fixed column width and scrolls, so names never run into each other.
const EDIT_GAP = 120, NAME_CHARS = 15, STAGE_HUES = 6

// A name on at most two lines; the rest is cut (the full name is in the station's <title>).
function wrap(name: string): string[] {
  const out: string[] = []
  for (const word of name.split(/\s+/)) {
    const last = out[out.length - 1]
    if (last !== undefined && (last + " " + word).length <= NAME_CHARS) out[out.length - 1] = last + " " + word
    else out.push(word)
  }
  const cut = (s: string) => (s.length > NAME_CHARS ? s.slice(0, NAME_CHARS - 1) + "…" : s)
  return out.length > 2 ? [cut(out[0]), cut(out.slice(1).join(" "))] : out.map(cut)
}

const live = (s: StationIn | undefined) => s?.state === "run" || s?.state === "ask"

export function LineMap({ stations, lineColor, selected, onSelect, onHover, edit }: Props) {
  const st = edit ? stagesOf(stations) : []
  const width = edit ? Math.max(1000, 100 + (st.length - 1) * EDIT_GAP) : 1000
  const { pos, segments, loops } = layout(stations, width, undefined, !!edit)
  const names = [...new Set(stations.map(s => s.stage).filter((n): n is string => !!n))]
  // In the editor there is no run state, so colour tells the stages apart.
  const hue = (s: StationIn) => {
    if (!edit || !s.stage) return undefined
    const c = `var(--stage-${(names.indexOf(s.stage) % STAGE_HUES) + 1})`
    return { "--line": c, "--line-text": c } as CSSProperties
  }
  // consecutive columns of one stage, underlined and named once
  const runs: { name: string; from: StationIn; to: StationIn }[] = []
  for (const g of st) {
    const name = g[0].stage ?? "", last = runs[runs.length - 1]
    if (last && last.name === name) last.to = g[0]
    else runs.push({ name, from: g[0], to: g[0] })
  }
  const split = st.some(g => g.length > 1)
  const stripY = split ? 220 : 180
  const topY = edit ? Math.min(0, ...loops.map(l => l.y - 6)) : 0
  const viewBox = edit ? `0 ${topY} ${width} ${stripY + 22 - topY}` : "0 0 1000 206"
  const by = Object.fromEntries(stations.map(s => [s.id, s]))
  const key = (id: string) => (e: KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect?.(id) }
  }
  const svg = (
    <svg className="map" viewBox={viewBox} style={width > 1000 ? { minWidth: width * 0.9 } : undefined} data-line={lineColor} role="group"
      aria-label={edit ? "Pipeline being edited" : "Stations of the pipeline and where the run is now"}>
      <g>
        {segments.map(sg => {
          const done = by[sg.from].state === "done", flow = done && live(by[sg.to])
          if (edit) return <path key={sg.from + ">" + sg.to} className="tk-o" d={sg.d} style={hue(by[sg.to])} />
          return (
            <g key={sg.from + ">" + sg.to}>
              <path className="tk-o" d={sg.d} />
              <path className={"tk-i" + (flow ? " flow" : "")} d={sg.d} style={{ opacity: done && !flow ? 0 : 1 }} />
              <path className="tk-d" d={sg.d} pathLength={1} style={{ strokeDashoffset: done ? 0 : 1 }} />
            </g>
          )
        })}
      </g>
      {loops.map(l => (
        <g key={"rw" + l.from}>
          <path className={"rw" + (!edit && by[l.from].loopOn ? " on" : "")} d={l.d} style={edit ? { stroke: "var(--ink-3)", opacity: 0.7 } : undefined} />
          {!edit && l.label && <text className={"rwl" + (by[l.from].loopOn ? " on" : "")} x={(pos[l.from].x + pos[l.to].x) / 2} y={9} textAnchor="middle">Send back loop</text>}
        </g>
      ))}
      <g>
        {stations.map(s => {
          const { x, y, labelAbove } = pos[s.id], gate = s.type === "gate", ly = labelAbove ? y - 40 : y + 40
          const cls = ["stn", edit && "edit", gate && "gate", !edit && s.state, s.id === selected && "sel"].filter(Boolean).join(" ")
          return (
            <g key={s.id} className={cls} style={hue(s)} data-step={s.id} tabIndex={0} role="button" aria-label={`${s.no} ${s.name}`}
              aria-pressed={s.id === selected} onClick={() => onSelect?.(s.id)} onKeyDown={key(s.id)}
              {...(!edit && onHover ? {
                onMouseEnter: (e: MouseEvent<SVGGElement>) => onHover(s.id, e.currentTarget), onFocus: (e: FocusEvent<SVGGElement>) => onHover(s.id, e.currentTarget),
                onMouseLeave: () => onHover(null, null), onBlur: () => onHover(null, null),
              } : {})}>
              {s.type === "input" ? <>
                <rect className="ring" x={x - 14} y={y - 14} width={28} height={28} rx={7} />
                <rect className="halo" x={x - 19} y={y - 19} width={38} height={38} rx={10} />
                <rect className="c" x={x - 14} y={y - 14} width={28} height={28} rx={7} />
              </> : gate ? <>
                <rect className="ring" x={x - 19} y={y - 14} width={38} height={28} rx={14} />
                <rect className="halo" x={x - 24} y={y - 19} width={48} height={38} rx={19} />
                <rect className="c" x={x - 19} y={y - 14} width={38} height={28} rx={14} />
              </> : <>
                <circle className="ring" cx={x} cy={y} r={14} />
                <circle className="halo" cx={x} cy={y} r={19} />
                <circle className="c" cx={x} cy={y} r={14} />
              </>}
              {GLYPH[s.type]?.(x, y) ?? <text className="no" x={x} y={y + 4} textAnchor="middle">{s.no}</text>}
              {edit ? (() => {
                const lines = wrap(s.name), first = labelAbove ? y - 38 - 14 * (lines.length - 1) : y + 36
                return <>
                  <title>{s.name}</title>
                  {lines.map((t, i) => <text key={i} className="n" x={x} y={first + 14 * i} textAnchor="middle">{t}</text>)}
                  <text className="s" x={x} y={first + 14 * (lines.length - 1) + 15} textAnchor="middle">{s.sub}</text>
                </>
              })() : <>
                <text className="n" x={x} y={ly} textAnchor="middle">{s.name}</text>
                <text className="s" x={x} y={ly + 16} textAnchor="middle">{s.sub}</text>
              </>}
            </g>
          )
        })}
      </g>
      {edit && st.slice(0, -1).map((g, i) => {
        const x = (pos[g[0].id].x + pos[st[i + 1][0].id].x) / 2, go = () => edit.onInsert(i), last = g[g.length - 1]
        return (
          <g key={"plus" + i} className="plus" role="button" tabIndex={0} aria-label={`Insert a station after ${last.no} ${last.name}`} onClick={go}
            onKeyDown={e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go() } }}>
            <circle cx={x} cy={96} r={10} />
            <path d={`M${x - 4} 96 H${x + 4} M${x} 92 V100`} />
          </g>
        )
      })}
      {runs.filter(r => r.name).map(r => {
        const x0 = pos[r.from.id].x - EDIT_GAP / 2 + 8, x1 = pos[r.to.id].x + EDIT_GAP / 2 - 8
        return (
          <g key={r.name + x0} className="stage" data-stage={r.name} style={hue(r.from)}>
            <rect x={x0} y={stripY} width={x1 - x0} height={3} rx={1.5} />
            <text x={(x0 + x1) / 2} y={stripY + 17} textAnchor="middle">{r.name.toUpperCase()}</text>
          </g>
        )
      })}
    </svg>
  )
  return edit ? <div className="mapscroll">{svg}</div> : svg
}
