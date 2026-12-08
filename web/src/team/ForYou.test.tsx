import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import type { TeamRequest } from "../api"
import { ForYou } from "./ForYou"

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const base: TeamRequest = {
  id: "r1", kind: "review", status: "open", from_email: "sam@x.io", from_name: "Sam", to_email: "ana@x.io",
  title: "Fix login", step_id: "g", steps: ["Code review"], branch: "feat/login", pipeline_file: ".claude/pipelines/p.yaml",
  run: 12, note: null, report: "# Fix login\n\nAll checks pass.", created_at: Date.now() / 1000, project: "k",
  project_name: "shop", can_send_back: true, reply: {},
}

function fetchSpy(body: unknown) {
  const calls: { url: string; body: any }[] = []
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    calls.push({ url, body: init.body ? JSON.parse(String(init.body)) : null })
    return new Response(JSON.stringify(body), { status: 200 })
  }))
  return calls
}

test("a review: send back needs a note, approve sends the answer", async () => {
  const calls = fetchSpy({ ok: true })
  const onChange = vi.fn()
  render(<ForYou requests={[base]} error="" onChange={onChange} onOpenRun={vi.fn()} />)
  expect(screen.getByRole("article", { name: "Fix login" })).toBeTruthy()
  expect(screen.getByText("feat/login")).toBeTruthy()
  const back = screen.getByRole("button", { name: "Send back" }) as HTMLButtonElement
  expect(back.disabled).toBe(true)
  fireEvent.change(screen.getByLabelText(/Note/), { target: { value: "add a test" } })
  expect(back.disabled).toBe(false)
  fireEvent.click(screen.getByRole("button", { name: "Approve" }))
  await waitFor(() => expect(onChange).toHaveBeenCalled())
  expect(calls[0].url).toBe("/api/shared/requests/r1/decide")
  expect(calls[0].body).toEqual({ project: "k", decision: "approve", note: "add a test" })
})

test("a hand-off: accept starts it here and opens the run", async () => {
  const calls = fetchSpy({ run_id: 44 })
  const onOpenRun = vi.fn()
  render(<ForYou requests={[{ ...base, kind: "handoff", steps: ["Verify", "Ship"] }]} error="" onChange={vi.fn()} onOpenRun={onOpenRun} />)
  fireEvent.click(screen.getByRole("button", { name: "Accept and start" }))
  await waitFor(() => expect(onOpenRun).toHaveBeenCalledWith("k", 44))
  expect(calls[0].url).toBe("/api/shared/requests/r1/accept")
})

test("a hand-off already running here links to its run", () => {
  const onOpenRun = vi.fn()
  render(<ForYou requests={[{ ...base, kind: "handoff", status: "accepted", reply: { run: 44, progress: { done: 1, total: 2 } } }]}
    error="" onChange={vi.fn()} onOpenRun={onOpenRun} />)
  expect(screen.getByText(/1 of 2 done/)).toBeTruthy()
  fireEvent.click(screen.getByRole("button", { name: "Open run 44" }))
  expect(onOpenRun).toHaveBeenCalledWith("k", 44)
})

test("nothing waiting says so", () => {
  render(<ForYou requests={[]} error="" onChange={vi.fn()} onOpenRun={vi.fn()} />)
  expect(screen.getByText("Nothing for you right now.")).toBeTruthy()
})
