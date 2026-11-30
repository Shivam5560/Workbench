import { expect, test } from "vitest"
import { layout, type StationIn } from "./layout"

const s = (id: string, no: string, name: string, type: StationIn["type"], extra: Partial<StationIn> = {}): StationIn =>
  ({ id, no, name, type, parallelGroup: null, backTo: null, state: "wait", sub: "", ...extra })

// jira-to-mr from the prototype: 11 stations, implement + write-tests in parallel, sign-off sends back to implement
const PROTOTYPE_STATIONS: StationIn[] = [
  s("fetch-ticket", "01", "Fetch ticket", "agent"),
  s("doc-review", "02", "Doc review", "gate"),
  s("write-spec", "03", "Write spec", "agent"),
  s("impact-scan", "04", "Impact scan", "agent"),
  s("spec-review", "05", "Spec review", "gate"),
  s("implement", "06", "Implement", "agent", { parallelGroup: 5 }),
  s("write-tests", "07", "Write tests", "agent", { parallelGroup: 5 }),
  s("run-tests", "08", "Run tests", "check"),
  s("code-review", "09", "Code review", "agent"),
  s("sign-off", "10", "Sign-off", "gate", { backTo: "implement" }),
  s("open-mr", "11", "Open MR", "action"),
]

test("main line on y=96, parallel pair on 56/136, labels alternate when more than nine stages", () => {
  const out = layout(PROTOTYPE_STATIONS)
  expect(out.pos["implement"]).toMatchObject({ y: 56, labelAbove: true })
  expect(out.pos["write-tests"].y).toBe(136)
  expect(out.pos["fetch-ticket"]).toMatchObject({ x: 50, y: 96 })
  expect(out.segments.filter(s => s.to === "run-tests")).toHaveLength(2)
  expect(out.loops).toEqual([expect.objectContaining({ from: "sign-off", to: "implement" })])
  // ten stages: odd stages on the main line put their label above
  expect(out.pos["doc-review"].labelAbove).toBe(true)
  expect(out.pos["write-spec"].labelAbove).toBe(false)
  expect(out.pos["write-tests"].labelAbove).toBe(false)
  expect(out.pos["open-mr"]).toMatchObject({ x: 960, labelAbove: true })
})

test("nine stages or fewer keep every main-line label below", () => {
  const out = layout(PROTOTYPE_STATIONS.slice(0, 5))
  expect(Object.values(out.pos).every(p => !p.labelAbove)).toBe(true)
  expect(out.segments.map(s => s.d)[0]).toBe("M50 96 H277.5")
})

test("a split track bends with rounded corners like the prototype", () => {
  const out = layout(PROTOTYPE_STATIONS)
  const up = out.segments.find(s => s.from === "spec-review" && s.to === "implement")!
  expect(up.d).toMatch(/^M\d+(\.\d+)? 96 H[\d.]+ Q[\d.]+ 96 [\d.]+ 89 L[\d.]+ 63 Q[\d.]+ 56 [\d.]+ 56 H[\d.]+$/)
})

test("one station sits in the middle; no stations give an empty map", () => {
  expect(layout([s("a", "01", "A", "agent")]).pos["a"]).toMatchObject({ x: 500, y: 96 })
  expect(layout([])).toEqual({ pos: {}, segments: [], loops: [] })
})

test("loops to the same target fly at different heights and only the outer one is labelled", () => {
  const out = layout([
    s("a", "01", "A", "agent"), s("g1", "02", "G1", "gate", { backTo: "a" }),
    s("b", "03", "B", "agent"), s("g2", "04", "G2", "gate", { backTo: "a" }),
  ])
  expect(out.loops.map(l => l.from)).toEqual(["g2", "g1"])
  expect(out.loops.map(l => l.y)).toEqual([16, 26])
  expect(out.loops.map(l => l.label)).toEqual([true, false])
  expect(out.loops[0].d).not.toBe(out.loops[1].d)
  expect(out.loops[1].d).toMatch(/Q[\d.]+ 26 /) // flies at 26
  expect(out.loops[1].d).toContain(`${out.pos["a"].x + 8 + 24}`) // lands 8px right of the target centre
})
