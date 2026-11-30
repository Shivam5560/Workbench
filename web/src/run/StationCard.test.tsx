import { useState } from "react"
import { afterEach, expect, test } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { LineMap } from "../lineMap/LineMap"
import type { StationIn } from "../lineMap/layout"
import { applyEvent, fromSnapshot } from "./reducer"
import { StationCard } from "./StationCard"
import { ev, snapshot, step } from "./testData"

afterEach(cleanup)

const state = applyEvent(fromSnapshot(snapshot([step("implement", "06", "Implement", "agent", "wait"), step("sign-off", "10", "Sign-off", "gate")])),
  ev(1, "step_status", "implement", { status: "run" }))

function Harness() {
  const [h, setH] = useState<{ id: string; el: SVGGElement } | null>(null)
  const stations: StationIn[] = state.steps.map(s => ({ id: s.id, no: s.no, name: s.name, type: s.type, parallelGroup: null, backTo: null, state: s.status, sub: "" }))
  const step = h && state.steps.find(s => s.id === h.id)
  return <>
    <LineMap stations={stations} lineColor="sky" onHover={(id, el) => setH(id && el ? { id, el } : null)} />
    {step && h && <StationCard step={step} el={h.el} now={5} />}
  </>
}

test("hovering a station shows its card", () => {
  render(<Harness />)
  const g = screen.getByRole("button", { name: "06 Implement" })
  fireEvent.mouseEnter(g)
  expect(screen.getByText("Working")).toBeTruthy()
  expect(screen.getByText("Agent")).toBeTruthy()
  expect(screen.getByText("Claude Code")).toBeTruthy()
  expect(screen.getByText("Click to open this step")).toBeTruthy()
  fireEvent.mouseLeave(g)
  expect(screen.queryByText("Click to open this step")).toBeNull()
  fireEvent.focus(screen.getByRole("button", { name: "10 Sign-off" }))
  expect(screen.queryByText("Agent")).toBeNull() // gates have no agent row
  expect(screen.getByText("Not started")).toBeTruthy()
})

test("active loop is drawn orange", () => {
  const st = (id: string, extra: Partial<StationIn>): StationIn => ({ id, no: "01", name: id, type: "agent", parallelGroup: null, backTo: null, state: "wait", sub: "", ...extra })
  const stations = [st("a", {}), st("g", { type: "gate", backTo: "a", loopOn: true })]
  const { container, rerender } = render(<LineMap stations={stations} lineColor="sky" />)
  expect(container.querySelector("path.rw.on")).toBeTruthy()
  expect(container.querySelector("text.rwl.on")).toBeTruthy()
  rerender(<LineMap stations={stations} lineColor="sky" edit={{ onInsert: () => {} }} />)
  expect(container.querySelector("path.rw.on")).toBeNull()
})

test("station card names the kind and says when it is asking a question", () => {
  const s = applyEvent(fromSnapshot(snapshot([step("q", "01", "Ask", "input", "ask")])), ev(1, "step_status", "q", { status: "ask" }))
  const el = document.createElementNS("http://www.w3.org/2000/svg", "g")
  render(<StationCard step={s.steps[0]} el={el} now={5} asking="question" />)
  expect(screen.getByText("Input step")).toBeTruthy()
  expect(screen.getByText("Asking you a question")).toBeTruthy()
})


test("the card shows the model only when the step has one", () => {
  const card = (model: string | null) => {
    const s = fromSnapshot(snapshot([step("a", "01", "A", "agent", "wait", { model })])).steps[0]
    render(<LineMap stations={[]} lineColor="sky" onHover={() => {}} />)
    return render(<StationCard step={s} el={document.body as never} now={5} />)
  }
  card("opus")
  expect(screen.getByText("Model")).toBeTruthy()
  expect(screen.getByText("opus")).toBeTruthy()
  cleanup()
  card(null)
  expect(screen.queryByText("Model")).toBeNull()
})
