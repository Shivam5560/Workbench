import { afterEach, expect, test } from "vitest"
import { cleanup, fireEvent, render } from "@testing-library/react"
import { iconFor, RunGraph } from "./RunGraph"
import { timeXs, type StationIn } from "./layout"

afterEach(cleanup)

const st = (id: string, type: StationIn["type"], state: StationIn["state"], extra: Partial<StationIn> = {}): StationIn =>
  ({ id, no: id, name: id, type, parallelGroup: null, backTo: null, state, sub: "", ...extra })

test("every station is a name plate with a lamp; your tasks stand behind a signal with the person mark", () => {
  const { container: c } = render(<RunGraph stations={[st("a", "agent", "done"), st("g", "gate", "ask"), st("i", "input", "wait")]} />)
  const g = (id: string) => c.querySelector(`[data-step="${id}"]`)!
  expect(g("a").classList.contains("agent")).toBe(true)
  expect(g("a").querySelector("rect.c")).toBeTruthy()
  expect(g("a").querySelector("circle.lp")).toBeTruthy()
  expect(g("a").querySelector(".sig")).toBeNull()
  for (const id of ["g", "i"]) {
    expect(g(id).classList.contains("you")).toBe(true)
    expect(g(id).querySelector(".sig .mark")).toBeTruthy()
  }
  expect(g("g").getAttribute("aria-label")).toBe("g g, your task")
  expect(g("g").classList.contains("ask")).toBe(true)
  expect(c.querySelectorAll(".train").length).toBe(1) // one train on the block that waits for you
})

test("the track into a waiting task flows; tracks ahead are muted", () => {
  const { container: c } = render(<RunGraph stations={[st("a", "agent", "done"), st("g", "gate", "ask"), st("b", "agent", "wait")]} />)
  const tracks = [...c.querySelectorAll("path.tk")].map(p => p.getAttribute("class"))
  expect(tracks).toEqual(["tk ask to-you", "tk wait"])
})

test("icons follow the step: type first, then the name", () => {
  expect(iconFor({ type: "check", name: "Lint" })).toBe("check")
  expect(iconFor({ type: "action", name: "Anything" })).toBe("ship")
  expect(iconFor({ type: "agent", name: "Write tests" })).toBe("test")
  expect(iconFor({ type: "agent", name: "Code review" })).toBe("review")
  expect(iconFor({ type: "agent", name: "Fetch ticket" })).toBe("fetch")
  expect(iconFor({ type: "agent", name: "Implement" })).toBe("code")
  expect(iconFor({ type: "agent", name: "Ponder" })).toBe("spark")
})

test("consecutive stations with a stage share a labelled band with a done count", () => {
  const { container: c } = render(<RunGraph stations={[
    st("a", "agent", "done", { stage: "Plan" }), st("b", "agent", "done", { stage: "Plan" }),
    st("c", "agent", "run", { stage: "Build" }), st("d", "agent", "wait"),
  ]} />)
  const bands = [...c.querySelectorAll(".band")]
  expect(bands.map(b => b.getAttribute("data-stage"))).toEqual(["Plan", "Build"])
  expect(bands[0].textContent).toContain("2/2")
  expect(bands[1].classList.contains("run")).toBe(true)
  expect(c.querySelector("svg")!.getAttribute("viewBox")).toBe("0 0 1000 234")
})

test("no stages, no bands", () => {
  const { container: c } = render(<RunGraph stations={[st("a", "agent", "done"), st("b", "agent", "wait")]} />)
  expect(c.querySelector(".band")).toBeNull()
  expect(c.querySelector("svg")!.getAttribute("viewBox")).toBe("0 0 1000 206")
})

test("time layout spaces stations by how long they took, never closer than the gap", () => {
  const xs = timeXs([st("a", "agent", "done", { secs: 100 }), st("b", "agent", "done", { secs: 1 }), st("c", "agent", "done", { secs: 300 })])!
  expect(xs[1] - xs[0]).toBeGreaterThanOrEqual(92)
  expect(xs[2] - xs[1]).toBeGreaterThan(xs[1] - xs[0])
  expect(Math.round(xs[2])).toBe(960)
  expect(timeXs([st("a", "agent", "wait")])).toBeUndefined()
})

test("stages that have not started keep full spacing at the end", () => {
  const xs = timeXs([st("a", "agent", "done", { secs: 500 }), st("b", "agent", "run", { secs: 10 }),
    ...["c", "d", "e", "f"].map(id => st(id, "agent", "wait"))])!
  for (let i = 2; i < xs.length; i++) expect(Math.round(xs[i] - xs[i - 1])).toBeGreaterThanOrEqual(92)
  expect(Math.round(xs[xs.length - 1])).toBeLessThanOrEqual(960)
})

test("the Cost overlay thickens tracks by spend and the Duration overlay prints times", () => {
  const s = [st("a", "agent", "done", { cost: 0.1, secs: 65 }), st("b", "agent", "done", { cost: 1, secs: 5 })]
  const { container: c, rerender } = render(<RunGraph stations={s} overlay="cost" />)
  const w = [...c.querySelectorAll<SVGPathElement>("path.tk")].map(p => parseFloat(p.style.strokeWidth))
  expect(w).toEqual([12])
  rerender(<RunGraph stations={s} overlay="duration" />)
  expect(c.querySelector('[data-step="a"] text.s')!.textContent).toBe("1:05")
})

test("the Cost overlay shows tokens for an agent with no cost, and no time on an input", () => {
  const s = [st("a", "agent", "done", { tokens: 140746 }), st("i", "input", "done", { secs: 10 })]
  s[1].sub = "0:10"
  const { container: c } = render(<RunGraph stations={s} overlay="cost" />)
  expect(c.querySelector('[data-step="a"] text.s')!.textContent).toBe("140.7k tok")
  expect(c.querySelector('[data-step="i"] text.s')!.textContent).toBe("Submitted")
})

test("selecting by click or keyboard", () => {
  const picked: string[] = []
  const { container: c } = render(<RunGraph stations={[st("a", "agent", "done"), st("b", "gate", "ask")]} onSelect={id => picked.push(id)} />)
  fireEvent.click(c.querySelector('[data-step="a"]')!)
  fireEvent.keyDown(c.querySelector('[data-step="b"]')!, { key: "Enter" })
  expect(picked).toEqual(["a", "b"])
})

test("the time layout draws a lead-in from the run's start; topology does not", () => {
  const s = [st("a", "agent", "done", { secs: 60 }), st("b", "agent", "run", { secs: 30 })]
  const { container: c, rerender } = render(<RunGraph stations={s} mode="time" />)
  expect(c.querySelector(".origin path")!.getAttribute("d")).toMatch(/^M50 96 H/)
  rerender(<RunGraph stations={s} />)
  expect(c.querySelector(".origin")).toBeNull()
})

test("a name too long for its plate is cut short; the label keeps the full name", () => {
  const s = [st("a", "agent", "done", { secs: 600, name: "Investigate the flaky integration suite" }), st("b", "agent", "done", { secs: 1 }), st("c", "agent", "run", { secs: 1 })]
  const { container: c } = render(<RunGraph stations={s} mode="time" />)
  const a = c.querySelector('[data-step="a"]')!
  expect(a.querySelector("text.n")!.textContent!.endsWith("…")).toBe(true)
  expect(a.getAttribute("aria-label")).toBe("a Investigate the flaky integration suite")
})

test("the graph takes the card's full width, and a long pipeline widens and scrolls instead of squeezing", () => {
  const few = render(<RunGraph stations={["a", "b", "c"].map(id => st(id, "agent", "done"))} />).container.querySelector("svg.rg") as SVGSVGElement
  expect(few.getAttribute("viewBox")!.startsWith("0 0 1000 ")).toBe(true)
  expect(few.style.width).toBe("100%")
  const ids = Array.from({ length: 20 }, (_, i) => "s" + i)
  const many = render(<RunGraph stations={ids.map(id => st(id, "agent", "done"))} />).container.querySelector("svg.rg") as SVGSVGElement
  expect(many.getAttribute("viewBox")!.startsWith("0 0 2218 ")).toBe(true) // 90 + 19 gaps of 112: room for name plates
  expect(many.style.width).toBe("100%")
  expect(parseFloat(many.style.minWidth)).toBeGreaterThan(1800) // wider than most cards: it scrolls instead of squeezing
})

test("names are shown in full on the map, however long", () => {
  const names = ["Implement", "Run tests", "Open MR", "Check the release notes against the spec"]
  const { container: c } = render(<RunGraph stations={names.map((n, i) => st("s" + i, "agent", "done", { name: n }))} />)
  expect([...c.querySelectorAll(".node .n")].map(t => t.textContent?.toLowerCase())).toEqual(names.map(n => n.toLowerCase()))
  expect(c.textContent).not.toContain("…")
})

test("the map zooms in and out, and the percentage resets it", () => {
  const { container: c, getByLabelText } = render(<RunGraph stations={[st("a", "agent", "done"), st("b", "agent", "wait")]} />)
  const width = () => (c.querySelector("svg.rg") as SVGElement).style.width
  expect(width()).toBe("100%")
  fireEvent.click(getByLabelText("Zoom in"))
  const zoomed = parseFloat(width())
  expect(getByLabelText("Reset zoom").textContent).toBe("110%")
  fireEvent.click(getByLabelText("Zoom out"))
  fireEvent.click(getByLabelText("Zoom out"))
  expect(parseFloat(width())).toBeLessThan(zoomed)
  fireEvent.click(getByLabelText("Reset zoom"))
  expect(width()).toBe("100%")
  for (let i = 0; i < 6; i++) fireEvent.click(getByLabelText("Zoom out"))
  expect(getByLabelText("Reset zoom").textContent).toBe("50%")
  expect((getByLabelText("Zoom out") as HTMLButtonElement).disabled).toBe(true)
})
