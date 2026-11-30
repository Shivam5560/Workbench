import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { getDiff } from "../api"
import { DiffView } from "./FileDiff"
import { StepPanel } from "./StepPanel"
import { applyEvent, fromSnapshot } from "./reducer"
import { ev, snapshot, step } from "./testData"

vi.mock("../api", () => ({ getDiff: vi.fn(), getTranscript: vi.fn(async () => []) }))
afterEach(cleanup)

const DIFF = "diff --git a/x.py b/x.py\nindex 1..2 100644\n--- a/x.py\n+++ b/x.py\n@@ -1,2 +1,2 @@\n keep\n-old\n+new\n"

test("a diff is colored by line, without git's headers", async () => {
  vi.mocked(getDiff).mockResolvedValue({ path: "x.py", diff: DIFF })
  const { container } = render(<DiffView runId={3} path="x.py" tick={0} />)
  await screen.findByText("+new")
  expect(getDiff).toHaveBeenCalledWith(3, "x.py")
  expect(container.querySelector(".fd-body .a")!.textContent).toContain("+new")
  expect(container.querySelector(".fd-body .d")!.textContent).toContain("-old")
  expect(container.querySelector(".fd-body")!.textContent).not.toContain("index 1..2")
})

test("an error from the server is shown in place", async () => {
  vi.mocked(getDiff).mockRejectedValue(new Error("Workbench doesn't show secret files."))
  render(<DiffView runId={3} path=".env" tick={0} />)
  expect(await screen.findByText("Workbench doesn't show secret files.")).toBeTruthy()
})

test("opening a changed file shows its diff in the middle column, and Back returns to the transcript", async () => {
  vi.mocked(getDiff).mockResolvedValue({ path: "x.py", diff: DIFF })
  let s = fromSnapshot(snapshot([step("implement", "05", "Implement", "agent")]))
  s = applyEvent(s, ev(1, "step_status", "implement", { status: "run" }))
  s = applyEvent(s, ev(2, "tool", "implement", { verb: "Edited", target: "x.py", diff: [1, 1] }))
  render(<StepPanel state={s} step={s.steps[0]} now={10} send={() => {}} followUp={() => {}} />)
  fireEvent.click(screen.getByRole("button", { name: /x\.py/ }))
  expect(screen.getByRole("region", { name: "Diff of x.py" })).toBeTruthy()
  expect(screen.queryByRole("region", { name: "Transcript" })).toBeNull()
  await screen.findByText("+new")
  fireEvent.click(screen.getByRole("button", { name: "Back to transcript" }))
  expect(screen.getByRole("region", { name: "Transcript" })).toBeTruthy()
})

test("a Codex edit with no line counts is still listed and opens", () => {
  let s = fromSnapshot(snapshot([step("tests", "06", "Write tests", "agent", "wait", { agent: "codex" })]))
  s = applyEvent(s, ev(1, "step_status", "tests", { status: "done" }))
  s = applyEvent(s, ev(2, "tool", "tests", { verb: "Edited", target: "/h/worktrees/p/b/tests/test_core.py", diff: null }))
  s = applyEvent(s, ev(3, "tool", "tests", { verb: "Ran", target: "pytest", diff: null }))
  render(<StepPanel state={s} step={s.steps[0]} now={10} send={() => {}} followUp={() => {}} />)
  expect(screen.getAllByRole("button", { name: /test_core\.py/ })).toHaveLength(1)
  expect(screen.queryByRole("button", { name: /pytest/ })).toBeNull()
})
