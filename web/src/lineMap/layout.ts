// Port of the prototype's stages()/layoutEM() (docs/spec/design/line-map.html), drawn in a 1000 x 206 viewBox.

export type StationState = "done" | "run" | "ask" | "wait" | "failed"

export type StationIn = {
  id: string
  no: string
  name: string
  type: "agent" | "gate" | "check" | "action" | "input"
  parallelGroup: number | null
  backTo: string | null
  state: StationState
  sub: string
  loopOn?: boolean // the send-back loop from this gate is the one being worked on
  stage?: string | null // pipeline `stage:`; consecutive stations with one stage share a band on the run graph
  secs?: number // time spent so far (run graph: time layout and Duration overlay)
  cost?: number // USD spent so far (run graph: Cost overlay)
  tokens?: number // shown in the Cost overlay when the agent reports no cost (Codex)
}

export const KIND_SUB: Record<StationIn["type"], string> = { agent: "", gate: "Gate", check: "Check", action: "Action", input: "Input" }

export type Pos = { x: number; y: number; labelAbove: boolean }
export type Path = { from: string; to: string; d: string }
// k-th loop into one target flies 10px lower and lands 8px right of the target; only the outermost (k = 0) is labelled.
export type Loop = Path & { y: number; label: boolean }

const MAIN_Y = 96
const TOP_Y = 56
const BOTTOM_Y = 136
const LOOP_Y = 16

const n = (v: number) => +v.toFixed(1)

// Consecutive stations of one parallel group share a stage.
export function stages(stations: StationIn[]): StationIn[][] {
  const out: StationIn[][] = []
  for (const s of stations) {
    const last = out[out.length - 1]
    if (s.parallelGroup !== null && last && last[0].parallelGroup === s.parallelGroup) last.push(s)
    else out.push([s])
  }
  return out
}

// A straight run, or the prototype's split: flat, a 45° diagonal with rounded corners, flat.
function track(x1: number, y1: number, x2: number, y2: number): string {
  if (y1 === y2) return `M${n(x1)} ${y1} H${n(x2)}`
  const dy = Math.abs(y2 - y1), s = Math.sign(y2 - y1), mx = (x1 + x2) / 2
  const a = mx - dy / 2, b = mx + dy / 2
  return `M${n(x1)} ${y1} H${n(a - 10)} Q${n(a)} ${y1} ${n(a + 7)} ${y1 + 7 * s} ` +
    `L${n(b - 7)} ${y2 - 7 * s} Q${n(b)} ${y2} ${n(b + 10)} ${y2} H${n(x2)}`
}

// The dotted send-back loop: up from the gate, back along the top, then down into the target.
// A target whose label sits above is joined diagonally on its outgoing track, clear of the label.
function loop(g: Pos, t: Pos, k: number, top: number): string {
  const y = top + 10 * k, v = y + 24, tx = t.x + 8 * k
  const head = `M${n(g.x)} ${g.y - 14} V${v} Q${n(g.x)} ${y} ${n(g.x - 24)} ${y}`
  if (t.labelAbove) {
    const ex = tx + 46, ey = t.y + 2, sx = ex + (ey - (v - 14))
    return `${head} H${n(sx + 26)} Q${n(sx + 10)} ${y} ${n(sx)} ${v - 14} L${n(ex)} ${ey}`
  }
  return `${head} H${n(tx + 24)} Q${n(tx)} ${y} ${n(tx)} ${v} V${t.y - 14}`
}

// `xs` (one x per stage, see stages()) replaces the even spacing, e.g. the run graph's time-scaled layout.
// x per stage in proportion to when it finished (a parallel stage ends with its slowest station), never closer
// than `gap`. Stages that have not started sit at the right end, `gap` apart; the timed ones fill the room left.
export function timeXs(stations: StationIn[], width = 1000, gap = 92): number[] | undefined {
  const st = stages(stations), right = width - 40
  const durs = st.map(g => Math.max(0, ...g.map(s => s.secs ?? 0)))
  let timed = durs.length
  while (timed > 0 && !durs[timed - 1]) timed--
  if (!timed) return undefined
  const future = durs.length - timed
  const end = Math.max(50 + (right - 50) * 0.35, right - future * gap) // where the last timed stage sits
  const total = durs.slice(0, timed).reduce((a, b) => a + b, 0)
  const xs: number[] = []
  let t = 0
  for (let i = 0; i < timed; i++) {
    t += durs[i]
    const want = 50 + ((end - 50) * t) / total
    xs.push(i ? Math.max(want, xs[i - 1] + gap) : want)
  }
  const k = xs[timed - 1] > end ? (end - 50) / (xs[timed - 1] - 50) : 1 // too many quick stages: squeeze the timed part only
  const out = xs.map(x => 50 + (x - 50) * k)
  const step = future ? Math.min(gap, (right - end) / future) : gap
  for (let j = 1; j <= future; j++) out.push(end + j * step)
  return out
}

// `below` (the editor) keeps every main-line label under the line, and lifts the loops clear of a parallel label.
export function layout(stations: StationIn[], width = 1000, xs?: number[], below = false): { pos: Record<string, Pos>; segments: Path[]; loops: Loop[] } {
  const st = stages(stations), N = st.length, alt = !below && N > 9, pos: Record<string, Pos> = {}
  const span = width - 90
  st.forEach((g, i) => {
    const x = xs?.[i] ?? (N > 1 ? 50 + (i * span) / (N - 1) : width / 2)
    if (g.length === 1) pos[g[0].id] = { x, y: MAIN_Y, labelAbove: alt && i % 2 === 1 }
    else g.forEach((s, j) => {
      pos[s.id] = { x, y: TOP_Y + (j * (BOTTOM_Y - TOP_Y)) / (g.length - 1), labelAbove: j === 0 }
    })
  })
  const segments: Path[] = []
  for (let i = 0; i < N - 1; i++)
    for (const a of st[i]) for (const b of st[i + 1]) {
      const p = pos[a.id], q = pos[b.id]
      segments.push({ from: a.id, to: b.id, d: track(p.x, p.y, q.x, q.y) })
    }
  const byTarget = new Map<string, StationIn[]>()
  for (const s of stations)
    if (s.backTo && pos[s.backTo] && pos[s.backTo].x < pos[s.id].x) byTarget.set(s.backTo, [...(byTarget.get(s.backTo) ?? []), s])
  const deepest = Math.max(1, ...[...byTarget.values()].map(g => g.length))
  const top = below && st.some(g => g.length > 1) ? -12 - 10 * (deepest - 1) : LOOP_Y
  const loops: Loop[] = [...byTarget].flatMap(([to, gates]) =>
    gates.sort((a, b) => pos[b.id].x - pos[a.id].x)
      .map((s, k) => ({ from: s.id, to, d: loop(pos[s.id], pos[to], k, top), y: top + 10 * k, label: k === 0 })))
  return { pos, segments, loops }
}
