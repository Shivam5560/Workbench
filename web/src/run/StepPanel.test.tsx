import { loads } from "./StepPanel"
import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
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

const ended = (status = "done") => {
  let s = base("done")
  s = applyEvent(s, ev(10, "run_status", null, { status }))
  return s
}

test("re-run button only on ended runs", () => {
  const onRerun = vi.fn(async () => {})
  const { unmount } = render(<StepPanel state={base("run")} step={base("run").steps[0]} now={10} send={() => {}} followUp={() => {}} onRerun={onRerun} />)
  expect(screen.queryByRole("button", { name: "Re-run from here" })).toBeNull()
  unmount()
  const s = ended("failed")
  render(<StepPanel state={s} step={s.steps[0]} now={10} send={() => {}} followUp={() => {}} onRerun={onRerun} />)
  screen.getByRole("button", { name: "Re-run from here" })
})

test("clicking re-run calls onRerun with the station, and shows a refusal", async () => {
  const onRerun = vi.fn(async () => { throw new Error("Implement did not finish in run 4, so this run can't start after it.") })
  const s = ended()
  render(<StepPanel state={s} step={s.steps[1]} now={10} send={() => {}} followUp={() => {}} onRerun={onRerun} />)
  screen.getByRole("button", { name: "Re-run from here" }).click()
  expect(onRerun).toHaveBeenCalledWith("sign-off", undefined)
  await screen.findByText("Implement did not finish in run 4, so this run can't start after it.")
})

test("iterate asks what testing found, then starts the next round with it", () => {
  const onRerun = vi.fn(async () => {})
  const s = ended()
  render(<StepPanel state={s} step={s.steps[0]} now={10} send={() => {}} followUp={() => {}} onRerun={onRerun} />)
  fireEvent.click(screen.getByRole("button", { name: "Iterate from here" }))
  const go = screen.getByRole("button", { name: "Start the next round" }) as HTMLButtonElement
  expect(go.disabled).toBe(true)
  fireEvent.change(screen.getByLabelText("What testing found"), { target: { value: "login 500s" } })
  fireEvent.click(go)
  expect(onRerun).toHaveBeenCalledWith("implement", "login 500s")
})

test("carried station says where it came from", () => {
  const s = fromSnapshot(snapshot([step("implement", "06", "Implement", "agent", "done", { carried_from: 40 })]))
  render(panel(s))
  screen.getByText(/Carried from run 40. It didn't run again/)
})

test("carried station shows what it took in the run it came from", () => {
  let s = fromSnapshot(snapshot([step("implement", "06", "Implement", "agent", "wait")]))
  s = applyEvent(s, ev(1, "step_status", "implement",
    { status: "done", carried_from: 40, carried: { usd: 1.25, tokens: 42000, secs: 125, models: [] } }))
  render(panel(s))
  screen.getByText("$1.25")
  expect(screen.getAllByText(/in run 40/).length).toBeGreaterThan(0)
  screen.getByText(/2:05/)
})

test("step panel lists the subagents still running", () => {
  let s = base("run")
  s = applyEvent(s, ev(10, "subagent", "implement", { id: "t1", name: "Task 1", status: "started" }))
  s = applyEvent(s, ev(11, "subagent", "implement", { id: "t2", name: "Task 2", status: "started" }))
  s = applyEvent(s, ev(12, "subagent", "implement", { id: "t1", name: "Task 1", status: "completed" }))
  render(panel(s))
  expect(screen.getByText("Subagents running")).toBeTruthy()
  expect(screen.getByText("Task 2")).toBeTruthy()
})

test("shows new and cached tokens, the peak context and what filled it", () => {
  const usage = (tokens: number, peak: number, chars: number) => ({ usd: 1, tokens,
    models: [{ model: "m", input: 100, write: 900, output: 1000, cached: 50000, usd: 1, rates: null }],
    context: { calls: 2, first: 40000, peak, largest: [{ name: "Bash", target: `cat ${chars}`, chars }] } })
  let s = applyEvent(base("run"), ev(20, "usage", "implement", usage(52000, 90000, 3000)))
  s = applyEvent(s, ev(21, "usage", "implement", usage(52000, 176000, 30000)))
  render(panel(s))
  expect(screen.getByText("New / cached").nextElementSibling!.textContent).toMatch(/^4(\.0)?k \/ 100(\.0)?k$/i)
  expect(screen.getByText("Peak context").nextElementSibling!.textContent).toMatch(/176.*4 calls/)
  expect(screen.getAllByRole("listitem").map(l => l.textContent)).toEqual([expect.stringContaining("cat 30000"), expect.stringContaining("cat 3000")])
})

test("the transcript opens full screen and comes back with the same button or Esc", () => {
  render(panel(base("run")))
  const box = () => screen.getByLabelText("Transcript")
  fireEvent.click(screen.getByRole("button", { name: "Full screen" }))
  expect(box().classList.contains("tx-full")).toBe(true)
  fireEvent.click(screen.getByRole("button", { name: "Back to normal size" }))
  expect(box().classList.contains("tx-full")).toBe(false)
  fireEvent.click(screen.getByRole("button", { name: "Full screen" }))
  fireEvent.keyDown(document, { key: "Escape" })
  expect(box().classList.contains("tx-full")).toBe(false)
})
