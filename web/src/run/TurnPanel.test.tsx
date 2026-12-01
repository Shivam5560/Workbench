import { afterEach, expect, test } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { applyEvent, fromSnapshot, type RunUI } from "./reducer"
import { reviewedStep, TurnPanel } from "./TurnPanel"
import { ev, snapshot, step } from "./testData"

afterEach(cleanup)

const run = (): RunUI => {
  let s = fromSnapshot(snapshot([step("plan", "01", "Plan", "agent"), step("review", "02", "Review plan", "gate", "wait", { on_send_back: "plan" }),
    step("build", "03", "Build", "agent")]))
  s = applyEvent(s, ev(1, "step_status", "plan", { status: "run" }))
  s = applyEvent(s, ev(2, "tool", "plan", { verb: "Created", target: "docs/plan.md", meta: null, diff: [48, 0] }, "agent"))
  s = applyEvent(s, ev(3, "text", "plan", { text: "draft" }, "agent"))
  s = applyEvent(s, ev(4, "output", "plan", { text: "# Plan: CSV export" }))
  s = applyEvent(s, ev(5, "step_status", "plan", { status: "done" }))
  s = applyEvent(s, ev(6, "step_status", "review", { status: "ask" }))
  return applyEvent(s, ev(7, "ask", "review", { ask_id: "g1", kind: "gate", payload: {} }))
}

test("the reducer keeps each step's output", () => {
  expect(run().steps[0].output).toBe("# Plan: CSV export")
})

test("a gate reviews its send-back step, an agent's ask reviews itself", () => {
  const s = run()
  expect(reviewedStep(s, s.pending[0])?.id).toBe("plan")
  expect(reviewedStep(s, { ...s.pending[0], kind: "question", step_id: "build" })?.id).toBe("build")
  const noBack = { ...s, steps: s.steps.map(x => x.id === "review" ? { ...x, on_send_back: null } : x) }
  expect(reviewedStep(noBack, noBack.pending[0])?.id).toBe("plan") // else the step before it
})

test("a gate gets the decision, what you're reviewing and its files", () => {
  let opened: string | null = null
  render(<TurnPanel state={run()} ask={run().pending[0]} waiting="Waiting 0:10" onTranscript={id => { opened = id }}>decide</TurnPanel>)
  expect(screen.getByLabelText("Your turn").textContent).toContain("decide")
  expect(screen.getByRole("heading", { name: "What you're reviewing" })).toBeTruthy()
  expect(screen.getByRole("heading", { name: "Plan: CSV export" })).toBeTruthy()
  expect(screen.getByText("docs/plan.md")).toBeTruthy()
  expect(screen.queryByLabelText("Transcript")).toBeNull()
  fireEvent.click(screen.getByRole("button", { name: "Full transcript" }))
  expect(opened).toBe("plan")
})

test("a question takes the middle too: the agent's last message is a quote in the card", () => {
  let s = run()
  s = applyEvent(s, ev(8, "step_status", "build", { status: "run" }))
  s = applyEvent(s, ev(9, "text", "build", { text: "Which filter should the export use?" }, "agent"))
  const ask = { ask_id: "q1", kind: "question" as const, step_id: "build", payload: {}, at: 9 }
  render(<TurnPanel state={s} ask={ask} waiting="" onTranscript={() => {}}>questions</TurnPanel>)
  expect(screen.queryByLabelText("Context")).toBeNull()
  const card = screen.getByLabelText("Your turn")
  expect(card.textContent).toContain("Which filter should the export use?")
  expect(card.textContent).toContain("questions")
  screen.getByRole("button", { name: "Full transcript" })
})
