import { loads } from "./StepPanel"
import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { applyEvent, fromSnapshot, type RunUI } from "./reducer"
import { defaultStep, inWorktree, StepPanel } from "./StepPanel"
import { ev, snapshot, step } from "./testData"

afterEach(() => { cleanup(); vi.useRealTimers() })

const base = (status: string): RunUI => {
  let s = fromSnapshot(snapshot([step("implement", "06", "Implement", "agent"), step("sign-off", "10", "Sign-off", "gate", "wait", { on_send_back: "implement" })]))
  s = applyEvent(s, ev(1, "step_status", "implement", { status: "run" }))
  for (const [i, t] of ["one", "two", "three"].entries()) s = applyEvent(s, ev(2 + i, "text", "implement", { text: t }))
  return status === "done" ? applyEvent(s, ev(9, "step_status", "implement", { status: "done" })) : s
}
const panel = (s: RunUI, id = "implement") =>
  <StepPanel state={s} step={s.steps.find(x => x.id === id)!} now={10} send={() => {}} followUp={() => {}} />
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
  expect(screen.getByText("Gates and inputs don't change files.")).toBeTruthy()
})


test("the details column shows the model and effort, or the agent's default", () => {
  const withModel = (model: string | null, effort: string | null = null) =>
    render(panel(fromSnapshot(snapshot([step("implement", "06", "Implement", "agent", "wait", { model, effort })]))))
  const { container, unmount } = withModel("opus", "high")
  expect(container.querySelector(".dmeta")!.textContent).toContain("ModelopusEfforthigh")
  unmount()
  expect(withModel(null).container.querySelector(".dmeta")!.textContent).toContain("ModelAgent's default")
})

test("Your turn replaces files and instructions while something waits", () => {
  const s = base("run")
  const { unmount } = render(<StepPanel state={s} step={s.steps[0]} now={10} send={() => {}} followUp={() => {}} />)
  expect(screen.getByRole("region", { name: "Files and instructions" })).toBeTruthy()
  unmount()
  render(<StepPanel state={s} step={s.steps[0]} now={10} send={() => {}} followUp={() => {}} turn={<section aria-label="Your turn" />} />)
  expect(screen.queryByRole("region", { name: "Files and instructions" })).toBeNull()
  expect(screen.getByRole("region", { name: "Your turn" })).toBeTruthy()
})

test("a running Codex step can't take messages", () => {
  let s = fromSnapshot(snapshot([step("tests", "06", "Write tests", "agent", "wait", { agent: "codex" })]))
  s = applyEvent(s, ev(1, "step_status", "tests", { status: "run" }))
  render(panel(s, "tests"))
  expect((screen.getByLabelText("Message to this step") as HTMLTextAreaElement).placeholder).toContain("Codex can't take messages during a step")
})

test("changed files are shown from the worktree root", () => {
  expect(inWorktree("/h/.workbench/worktrees/abc/feature_led-7-ae1/ledger/core.py")).toBe("ledger/core.py")
  expect(inWorktree("C:\\h\\worktrees\\abc\\b\\src\\a.ts")).toBe("src/a.ts")
  expect(inWorktree("ledger/core.py")).toBe("ledger/core.py")
})

test("with nothing picked, the lower panels show the step asking you, else the running one", () => {
  const s = base("run")
  expect(defaultStep(s)!.id).toBe("implement")
  expect(defaultStep(applyEvent(s, ev(20, "step_status", "sign-off", { status: "ask" })))!.id).toBe("sign-off")
})

test("what a step loads follows its context level", () => {
  expect(loads("claude-code", "full")).toContain("MCP servers")
  expect(loads("claude-code", "lean")).not.toContain("MCP")
  expect(loads("codex", "lean")).toBe(loads("codex", "full"))
})
