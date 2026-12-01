import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { Transcript } from "./Transcript"

const recs = vi.hoisted(() => ({ list: [] as Record<string, unknown>[] }))
vi.mock("../api", () => ({ getTranscript: vi.fn(async () => recs.list) }))

afterEach(cleanup)
const show = async (list: Record<string, unknown>[]) => {
  recs.list = list
  render(<Transcript runId={1} step="a" tick={0} />)
  await waitFor(() => expect(document.querySelector(".txlog")).toBeTruthy())
}
const tool = (id: string, name: string, input: Record<string, unknown>) => ({ kind: "tool", id, name, verb: "Ran", input })
const res = (id: string, text: string, is_error = false) => ({ kind: "tool_result", tool_use_id: id, text, is_error })

test("prompt first as a You block, then agent text", async () => {
  await show([{ kind: "prompt", text: "Fix the bug" }, { kind: "text", text: "On it" }])
  const you = document.querySelector(".tx-you")!
  expect(you.textContent).toContain("You")
  expect(you.textContent).toContain("Fix the bug")
  expect(document.querySelector(".txlog")!.children[1].textContent).toBe("On it")
})

test("tool header shows the command and the result is joined by id", async () => {
  await show([tool("t1", "Bash", { command: "npm test" }), tool("t2", "Read", { file_path: "a.ts" }), res("t2", "file body"), res("t1", "all green")])
  expect(screen.getByText("Bash(npm test)")).toBeTruthy()
  expect(screen.getByText("Read(a.ts)")).toBeTruthy()
  const [first] = document.querySelectorAll(".tx-tool")
  expect(first.textContent).toContain("all green")
  expect(first.textContent).not.toContain("file body")
})

test("long result shows 5 lines, Show more reveals the rest", async () => {
  const text = Array.from({ length: 8 }, (_, i) => `line${i}`).join("\n")
  await show([tool("t1", "Bash", { command: "ls" }), res("t1", text)])
  expect(screen.queryByText(/line7/)).toBeNull()
  fireEvent.click(screen.getByRole("button", { name: /Show more/ }))
  expect(document.querySelector(".tx-res pre")!.textContent).toContain("line7")
})

test("error result gets the error class", async () => {
  await show([tool("t1", "Bash", { command: "x" }), res("t1", "boom", true)])
  expect(document.querySelector(".tx-res.err")!.textContent).toContain("boom")
})

test("thinking is collapsed until opened; Edit input shows a -/+ diff", async () => {
  await show([{ kind: "thinking", text: "hmm secret plan" }, tool("t1", "Edit", { file_path: "f.py", old_string: "a", new_string: "b" })])
  expect(screen.queryByText("hmm secret plan")).toBeNull()
  fireEvent.click(screen.getByRole("button", { name: /Thinking/ }))
  expect(screen.getByText("hmm secret plan")).toBeTruthy()
  fireEvent.click(screen.getByRole("button", { name: /Input/ }))
  expect(document.querySelector(".tx-diff del")!.textContent).toBe("− a")
  expect(document.querySelector(".tx-diff ins")!.textContent).toBe("+ b")
})

test("a check shows where it ran, its exit code and the end of its output", async () => {
  const output = Array.from({ length: 30 }, (_, i) => `line ${i + 1}`).join("\n") + "\n"
  await show([{ ts: 1, kind: "check", run: "make", exit: 2, machine: "box", output }])
  expect(await screen.findByText("Failed · exit 2 · on box")).toBeTruthy()
  expect(screen.getByText(/line 30/).textContent).not.toContain("line 16\n")
  fireEvent.click(screen.getByRole("button", { name: "Show 16 earlier lines" }))
  expect(screen.getByText(/line 30/).textContent).toContain("line 1\n")
})

test("subagent records show under their own tab, the main agent's by default", async () => {
  await show([
    { kind: "text", text: "main says" },
    { kind: "subagent", id: "k1", tool_use_id: "a1", name: "Scan repo", status: "started" },
    { kind: "text", text: "sub says", agent: "a1" },
  ])
  expect(screen.queryByText("sub says")).toBeNull()
  fireEvent.click(screen.getByRole("button", { name: /Scan repo/ }))
  expect(screen.getByText("sub says")).toBeTruthy()
  expect(screen.queryByText("main says")).toBeNull()
  fireEvent.click(screen.getByRole("button", { name: "All" }))
  expect(screen.getByText("main says")).toBeTruthy()
  expect(document.querySelector(".tx-nested")!.textContent).toContain("Scan repo")
})

test("tabs name each agent's model; a running subagent can be stopped and messaged", async () => {
  const onStop = vi.fn(), onTarget = vi.fn()
  recs.list = [
    { kind: "text", text: "main", model: "claude-sonnet-5-5" },
    { kind: "subagent", id: "k1", tool_use_id: "a1", name: "Task 1", status: "started" },
    { kind: "text", text: "sub", agent: "a1", model: "claude-opus-5-5-20261001" },
  ]
  render(<Transcript runId={1} step="a" tick={0} running onStop={onStop} onTarget={onTarget} />)
  await waitFor(() => expect(screen.getByText("sonnet-5-5")).toBeTruthy())
  expect(screen.getByText("opus-5-5")).toBeTruthy()
  fireEvent.click(screen.getByRole("button", { name: /Task 1/ }))
  expect(onTarget).toHaveBeenLastCalledWith(expect.objectContaining({ name: "Task 1", task: "k1" }))
  fireEvent.click(screen.getByRole("button", { name: "Stop subagent" }))
  expect(onStop).toHaveBeenCalledWith("k1")
})
