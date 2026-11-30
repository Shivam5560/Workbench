import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { applyEvent, fromSnapshot, type RunUI } from "./reducer"
import { StepPanel } from "./StepPanel"
import { ev, snapshot, step } from "./testData"

afterEach(() => { cleanup(); vi.useRealTimers() })

const base = (status: string): RunUI => {
  let s = fromSnapshot(snapshot([step("implement", "06", "Implement", "agent"), step("sign-off", "10", "Sign-off", "gate", "wait", { on_send_back: "implement" })]))
  s = applyEvent(s, ev(1, "step_status", "implement", { status: "run" }))
  for (const [i, t] of ["one", "two", "three"].entries()) s = applyEvent(s, ev(2 + i, "text", "implement", { text: t }))
  return status === "done" ? applyEvent(s, ev(9, "step_status", "implement", { status: "done" })) : s
}
const panel = (s: RunUI, id = "implement") =>
  <StepPanel state={s} step={s.steps.find(x => x.id === id)!} now={10} onClose={() => {}} send={() => {}} followUp={() => {}} />
vi.mock("../api", () => ({ getTranscript: vi.fn(async () => []) }))

test("no Replay button: the transcript is fetched, not replayed", () => {
  const { unmount } = render(panel(base("run")))
  expect(screen.queryByRole("button", { name: "Replay" })).toBeNull()
  unmount()
  render(panel(base("done"), "sign-off"))
  expect(screen.queryByRole("button", { name: "Replay" })).toBeNull()
})

test("step panel shows an input step's record", () => {
  const s = fromSnapshot(snapshot([step("in", "01", "Brief", "input", "wait")]))
  render(panel(s, "in"))
  expect(screen.getByText("Input step")).toBeTruthy()
  expect(screen.getByText("Not reached yet")).toBeTruthy()
  expect(screen.queryByText("Instructions")).toBeNull()
})


test("the sub line shows the model only when set", () => {
  const withModel = (model: string | null) => {
    const s = fromSnapshot(snapshot([step("implement", "06", "Implement", "agent", "wait", { model })]))
    return render(panel(s))
  }
  const { container, unmount } = withModel("opus")
  expect(container.querySelector(".sub")!.textContent).toContain("Claude Code · opus")
  unmount()
  const r = withModel(null)
  expect(r.container.querySelector(".sub")!.textContent).not.toContain("·  ")
  expect(r.container.querySelector(".sub")!.textContent).toContain("Claude Code")
})
