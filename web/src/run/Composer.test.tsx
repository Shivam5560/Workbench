import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { applyEvent, fromSnapshot } from "./reducer"
import { ev, snapshot, step } from "./testData"
import { Composer } from "./Composer"

afterEach(cleanup)

test("composer is disabled with a reason while only a gate waits", () => {
  let s = fromSnapshot(snapshot())
  s = applyEvent(s, ev(1, "step_status", "sign-off", { status: "ask" }))
  s = applyEvent(s, ev(2, "ask", "sign-off", { ask_id: "g1", kind: "gate", payload: {} }))
  render(<Composer state={s} onSend={() => {}} />)
  const box = screen.getByRole("textbox") as HTMLTextAreaElement
  expect(box.disabled).toBe(true)
  expect(box.placeholder).toBe("The run is waiting for your answer on the right.")
})

test("To chips list running agent steps and Enter sends to the chosen one", () => {
  const onSend = vi.fn()
  let s = fromSnapshot(snapshot())
  s = applyEvent(s, ev(1, "step_status", "implement", { status: "run" }))
  s = applyEvent(s, ev(2, "step_status", "write-tests", { status: "run" }))
  render(<Composer state={s} onSend={onSend} />)
  fireEvent.click(screen.getByRole("button", { name: /Write tests/ }))
  const box = screen.getByRole("textbox") as HTMLTextAreaElement
  expect(box.placeholder).toBe("Message Claude Code in Write tests")
  fireEvent.change(box, { target: { value: "also cover a zero fee" } })
  fireEvent.keyDown(box, { key: "Enter" })
  expect(onSend).toHaveBeenCalledWith("write-tests", "also cover a zero fee")
})

test("only Claude Code steps take messages during a step", () => {
  let s = fromSnapshot(snapshot([step("review", "09", "Code review", "agent", "wait", { agent: "codex" })]))
  s = applyEvent(s, ev(1, "step_status", "review", { status: "run" }))
  render(<Composer state={s} onSend={() => {}} />)
  const box = screen.getByRole("textbox") as HTMLTextAreaElement
  expect(box.disabled).toBe(true)
  expect(box.placeholder).toBe("Codex can't take messages during a step. Ask it a follow-up when the step finishes.")
})
