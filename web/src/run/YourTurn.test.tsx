import { afterEach, expect, test, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { applyEvent, fromSnapshot } from "./reducer"
import { ev, snapshot, step } from "./testData"
import { YourTurn } from "./YourTurn"

afterEach(cleanup)

const asking = (data: Record<string, unknown>, step: string) => applyEvent(fromSnapshot(snapshot()), ev(1, "ask", step, data))

test("permission card shows the exact command unbroken and three actions", () => {
  const onAnswer = vi.fn()
  const s = asking({ ask_id: "a1", kind: "permission", payload: { tool: "Bash", input: { command: "mvn -q test" }, rule: "Bash(mvn *)" } }, "write-tests")
  render(<YourTurn state={s} onAnswer={onAnswer} />)
  expect(screen.getByText("mvn -q test").tagName).toBe("CODE")
  screen.getByRole("button", { name: "Always allow mvn" })
  screen.getByRole("button", { name: "Don't allow" })
  screen.getByText("Bash(mvn *)")
  fireEvent.click(screen.getByRole("button", { name: "Allow once" }))
  expect(onAnswer).toHaveBeenCalledWith("a1", "allow_once", undefined)
})

test("gate card approves into the next station and sends back with the note", () => {
  const onAnswer = vi.fn()
  render(<YourTurn state={asking({ ask_id: "g1", kind: "gate", payload: {} }, "sign-off")} onAnswer={onAnswer} />)
  screen.getByRole("button", { name: "Approve and open MR" })
  fireEvent.change(screen.getByPlaceholderText("Sending it back? Say what to change (optional)"), { target: { value: "Cap first" } })
  fireEvent.click(screen.getByRole("button", { name: "Send back" }))
  expect(onAnswer).toHaveBeenCalledWith("g1", "send_back", "Cap first")
})

test("budget and failed-check cards", () => {
  const onAnswer = vi.fn()
  const { unmount } = render(<YourTurn state={asking({ ask_id: "b1", kind: "budget", payload: { spent_usd: 5.02, budget_usd: 5 } }, "implement")} onAnswer={onAnswer} />)
  fireEvent.click(screen.getByRole("button", { name: "Allow $5.00 more" }))
  expect(onAnswer).toHaveBeenCalledWith("b1", "raise", undefined)
  unmount()
  render(<YourTurn state={asking({ ask_id: "c1", kind: "check_failed", payload: {} }, "implement")} onAnswer={onAnswer} />)
  screen.getByRole("button", { name: "Retry" })
  fireEvent.click(screen.getByRole("button", { name: "Stop the run" }))
  expect(onAnswer).toHaveBeenLastCalledWith("c1", "stop", undefined)
})

test("nothing-waiting empty state copy", () => {
  render(<YourTurn state={fromSnapshot(snapshot())} onAnswer={() => {}} />)
  screen.getByText("Nothing needs you right now")
})

test("gate with nowhere to send back offers only approve", () => {
  const s = applyEvent(fromSnapshot(snapshot([step("doc-review", "02", "Doc review", "gate"), step("open-mr", "11", "Open MR", "action")])),
    ev(1, "ask", "doc-review", { ask_id: "g2", kind: "gate", payload: {} }))
  render(<YourTurn state={s} onAnswer={() => {}} />)
  screen.getByRole("button", { name: "Approve and open MR" })
  expect(screen.queryByRole("button", { name: "Send back" })).toBeNull()
  expect(screen.queryByPlaceholderText("Sending it back? Say what to change (optional)")).toBeNull()
})

test("linked folder card shows the folder, where it was named, and three actions", () => {
  const onAnswer = vi.fn()
  const s = asking({ ask_id: "f1", kind: "folder", payload: { path: "../broker-frontend", name: "broker-frontend", write: false,
    tool: "Read", source: "From CLAUDE.md, line 14", quote: "The frontend lives in ../broker-frontend" } }, "implement")
  render(<YourTurn state={s} onAnswer={onAnswer} />)
  screen.getByText("Wants to read another repo")
  screen.getByText("Read only: nothing in that repo will be changed.")
  screen.getByText('From CLAUDE.md, line 14: "The frontend lives in ../broker-frontend"')
  screen.getByText('"Always allow" saves it in project settings, under Linked folders.')
  fireEvent.click(screen.getByRole("button", { name: "Always allow" }))
  expect(onAnswer).toHaveBeenCalledWith("f1", "always", undefined)
})

test("linked folder card for a write says so", () => {
  const s = asking({ ask_id: "f2", kind: "folder", payload: { path: "../fe", name: "fe", write: true, tool: "Edit", source: "Added by you", quote: null } }, "implement")
  render(<YourTurn state={s} onAnswer={() => {}} />)
  screen.getByText("Wants to change files in another repo")
  screen.getByText("Claude Code wants to change files there.")
  screen.getByRole("button", { name: "Don't allow" })
})

test("linked folder card for a command doesn't promise read only", () => {
  const s = asking({ ask_id: "f3", kind: "folder", payload: { path: "../fe", name: "fe", write: false, tool: "Bash", source: "Added by you", quote: null } }, "implement")
  render(<YourTurn state={s} onAnswer={() => {}} />)
  screen.getByText("Claude Code wants to run a command there. You'll see the command before it runs.")
  expect(screen.queryByText("Read only: nothing in that repo will be changed.")).toBeNull()
})

const fieldsPayload = {
  fields: [{ id: "depth", label: "Depth", kind: "choice", required: true, help: null, default: null, options: [{ label: "Low", description: null }, { label: "High", description: null }] }],
  values: { depth: "Low" },
}
const questions = [
  { question: "Which db?", header: "DB", multiSelect: false, options: [{ label: "PG (Recommended)", description: "solid" }, { label: "SQLite", description: "small" }] },
  { question: "Which extras?", header: "Extras", multiSelect: true, options: [{ label: "A", description: "a" }, { label: "B", description: "b" }] },
]

test("input card is titled with the step, prefilled, and submits cleaned values", () => {
  const onAnswer = vi.fn()
  render(<YourTurn state={asking({ ask_id: "i1", kind: "input", payload: fieldsPayload }, "implement")} onAnswer={onAnswer} />)
  screen.getByRole("heading", { name: "Implement" })
  fireEvent.click(screen.getByRole("button", { name: "Submit" }))
  expect(onAnswer).toHaveBeenCalledWith("i1", "submit", undefined, { depth: "Low" })
})

test("input card blocks Submit while a required field is empty", () => {
  render(<YourTurn state={asking({ ask_id: "i2", kind: "input", payload: { ...fieldsPayload, values: {} } }, "implement")} onAnswer={() => {}} />)
  expect((screen.getByRole("button", { name: "Submit" }) as HTMLButtonElement).disabled).toBe(true)
})

test("questions are listed on the left; the current one's options show, one question at a time", () => {
  render(<YourTurn state={asking({ ask_id: "q1", kind: "question", payload: { questions } }, "implement")} onAnswer={() => {}} />)
  screen.getByRole("heading", { name: "Claude Code has 2 questions" })
  screen.getByText("Question 1 of 2")
  const list = screen.getByRole("list", { name: "Questions" })
  expect(list.textContent).toContain("Which db?"); expect(list.textContent).toContain("Which extras?")
  screen.getByRole("button", { name: "Question 1: DB" }); screen.getByRole("button", { name: "Question 2: Extras" })
  screen.getByText("solid")
  expect(screen.getAllByRole("radio").length).toBe(2)
  expect(screen.queryAllByRole("checkbox").length).toBe(0)
  expect((screen.getByRole("button", { name: "Previous question" }) as HTMLButtonElement).disabled).toBe(true)
  fireEvent.click(screen.getByRole("button", { name: "Next question" }))
  screen.getByText("Question 2 of 2")
  expect(screen.getAllByRole("checkbox").length).toBe(2)
  fireEvent.click(screen.getByRole("button", { name: "Question 1: DB" }))
  expect(screen.getAllByRole("radio").length).toBe(2)
  screen.getByText("Skip lets the agent go on with its recommended option.")
})

test("Submit answers waits for every question and sends other text", () => {
  const onAnswer = vi.fn()
  render(<YourTurn state={asking({ ask_id: "q2", kind: "question", payload: { questions } }, "implement")} onAnswer={onAnswer} />)
  fireEvent.click(screen.getByLabelText(/SQLite/))
  fireEvent.click(screen.getByRole("button", { name: "Next question" }))
  const submit = screen.getByRole("button", { name: "Submit answers" }) as HTMLButtonElement
  expect(submit.disabled).toBe(true)
  screen.getByText("1 question left")
  fireEvent.click(screen.getByLabelText(/^A/)); fireEvent.click(screen.getByLabelText(/^B/))
  fireEvent.click(submit)
  expect(onAnswer).toHaveBeenLastCalledWith("q2", "answer", undefined, { "Which db?": "SQLite", "Which extras?": "A, B" })
  cleanup()
  render(<YourTurn state={asking({ ask_id: "q4", kind: "question", payload: { questions } }, "implement")} onAnswer={onAnswer} />)
  fireEvent.change(screen.getByRole("textbox", { name: "Other" }), { target: { value: "Green" } })
  fireEvent.click(screen.getByRole("button", { name: "Next question" }))
  fireEvent.click(screen.getByLabelText(/^A/))
  fireEvent.click(screen.getByRole("button", { name: "Submit answers" }))
  expect(onAnswer).toHaveBeenLastCalledWith("q4", "answer", undefined, { "Which db?": "Green", "Which extras?": "A" })
})

test("picking a single-choice option moves on; keys pick and move", () => {
  vi.useFakeTimers()
  render(<YourTurn state={asking({ ask_id: "q5", kind: "question", payload: { questions } }, "implement")} onAnswer={() => {}} />)
  fireEvent.click(screen.getByLabelText(/SQLite/))
  act(() => { vi.advanceTimersByTime(400) })
  screen.getByText("Question 2 of 2")
  const card = screen.getByRole("group", { name: /Which extras/ })
  fireEvent.keyDown(card, { key: "2" })
  expect((screen.getByLabelText(/^B/) as HTMLInputElement).checked).toBe(true)
  fireEvent.keyDown(card, { key: "ArrowLeft" })
  screen.getByText("Question 1 of 2")
  vi.useRealTimers()
})

test("one question has no stepper", () => {
  render(<YourTurn state={asking({ ask_id: "q6", kind: "question", payload: { questions: [questions[0]] } }, "implement")} onAnswer={() => {}} />)
  expect(screen.queryByText("Question 1 of 1")).toBeNull()
  expect(screen.queryByRole("button", { name: "Next question" })).toBeNull()
  screen.getByRole("button", { name: "Submit answers" })
})

test("question card Skip sends skip", () => {
  const onAnswer = vi.fn()
  render(<YourTurn state={asking({ ask_id: "q3", kind: "question", payload: { questions: [questions[0]] } }, "implement")} onAnswer={onAnswer} />)
  screen.getByRole("heading", { name: "Claude Code has a question" })
  fireEvent.click(screen.getByRole("button", { name: "Skip" }))
  expect(onAnswer).toHaveBeenCalledWith("q3", "skip", undefined)
})
