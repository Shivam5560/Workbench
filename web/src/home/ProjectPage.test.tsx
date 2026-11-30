import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { ProjectPage } from "./ProjectPage"

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

// Copied from EditorView.test.tsx
type Reply = { status?: number; body: unknown }
// Routes by "METHOD path-substring"; the first match wins. Records every request.
function mockFetch(routes: Record<string, Reply | (() => Reply)>) {
  const calls: { method: string; url: string; body: any }[] = []
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET"
    calls.push({ method, url, body: init.body ? JSON.parse(String(init.body)) : null })
    const hit = Object.entries(routes).find(([k]) => { const [m, p] = k.split(" "); return m === method && url.includes(p) })
    if (!hit) return new Response(JSON.stringify({ error: "no route" }), { status: 404 })
    const r = typeof hit[1] === "function" ? hit[1]() : hit[1]
    return new Response(JSON.stringify(r.body), { status: r.status ?? 200 })
  }))
  return calls
}

const project = { key: "k", path: "C:/code/demo", name: "demo", line_index: 0 }
const pipe = { file: ".claude/pipelines/p.yaml", name: "P", default: true, agent: "claude-code",
  steps: [{ id: "a", no: "01", name: "A", type: "agent", agent: "claude-code", parallel_group: null, on_send_back: null }] }

test("says Claude Code not found and blocks Start run", async () => {
  mockFetch({
    "GET /pipelines": { body: { pipelines: [pipe], errors: [] } },
    "GET /api/agents": { body: [{ name: "claude-code", label: "Claude Code", available: false, reason: "Claude Code not found at: claude" }] },
  })
  render(<ProjectPage project={project} tick={0} onStarted={() => {}} onEdit={() => {}} />)
  expect(await screen.findByText("Claude Code not found. Install Claude Code, then restart workbench.")).toBeTruthy()
  expect(screen.getByText("Claude Code not found at: claude")).toBeTruthy()
  expect((screen.getByRole("button", { name: "Start run" }) as HTMLButtonElement).disabled).toBe(true)
})

test("says a missing Codex is not found and blocks Start run", async () => {
  mockFetch({
    "GET /pipelines": { body: { pipelines: [{ ...pipe, steps: [{ ...pipe.steps[0], agent: "codex" }] }], errors: [] } },
    "GET /api/agents": { body: [{ name: "codex", label: "Codex", available: false, reason: "Codex not found at: codex" }] },
  })
  render(<ProjectPage project={project} tick={0} onStarted={() => {}} onEdit={() => {}} />)
  expect(await screen.findByText("Codex not found. Install it, then start the run again.")).toBeTruthy()
  expect((screen.getByRole("button", { name: "Start run" }) as HTMLButtonElement).disabled).toBe(true)
})

const withInputs = { ...pipe, inputs: [
  { id: "jira", label: "Jira ticket", kind: "text", required: true, help: null, default: null, options: [] },
  { id: "notes", label: "Notes", kind: "longtext", required: false, help: null, default: null, options: [] },
] }

test("start form shows the pipeline's inputs and blocks Start until required are filled", async () => {
  mockFetch({ "GET /pipelines": { body: { pipelines: [withInputs], errors: [] } }, "GET /api/agents": { body: [] } })
  render(<ProjectPage project={project} tick={0} onStarted={() => {}} onEdit={() => {}} />)
  const jira = await screen.findByLabelText("Jira ticket *")
  fireEvent.change(screen.getByLabelText("Title"), { target: { value: "T" } })
  const start = screen.getByRole("button", { name: "Start run" }) as HTMLButtonElement
  expect(start.disabled).toBe(true)
  fireEvent.change(jira, { target: { value: "ABC-1" } })
  expect(start.disabled).toBe(false)
})

test("start sends cleaned inputs and shows a 422 field error", async () => {
  let n = 0
  const calls = mockFetch({
    "GET /pipelines": { body: { pipelines: [withInputs], errors: [] } }, "GET /api/agents": { body: [] },
    "POST /runs": () => (n++ === 0 ? { status: 422, body: { error: "Not a Jira key.", field: "jira" } } : { body: { run_id: 1, queue_position: 0 } }),
  })
  const onStarted = vi.fn()
  render(<ProjectPage project={project} tick={0} onStarted={onStarted} onEdit={() => {}} />)
  fireEvent.change(await screen.findByLabelText("Jira ticket *"), { target: { value: "ABC-1" } })
  fireEvent.change(screen.getByLabelText("Title"), { target: { value: "T" } })
  fireEvent.click(screen.getByRole("button", { name: "Start run" }))
  expect(await screen.findByText("Not a Jira key.")).toBeTruthy()
  const post = calls.find(c => c.method === "POST")!
  expect(post.body).toEqual({ pipeline_file: pipe.file, title: "T", branch: null, inputs: { jira: "ABC-1" } })
  fireEvent.click(screen.getByRole("button", { name: "Start run" }))
  await waitFor(() => expect(onStarted).toHaveBeenCalledWith(1, "k"))
})

test("Start run says Starting… while the request is out", async () => {
  mockFetch({ "GET /pipelines": { body: { pipelines: [pipe], errors: [] } }, "GET /api/agents": { body: [] } })
  let release!: () => void
  const fetchMock = globalThis.fetch as any
  const plain = fetchMock.getMockImplementation()
  fetchMock.mockImplementation((url: string, init: RequestInit = {}) => init.method === "POST"
    ? new Promise(r => { release = () => r(new Response(JSON.stringify({ run_id: 2, queue_position: 0 }))) })
    : plain(url, init))
  const onStarted = vi.fn()
  render(<ProjectPage project={project} tick={0} onStarted={onStarted} onEdit={() => {}} />)
  await screen.findByRole("option", { name: "P (default)" })
  fireEvent.change(screen.getByLabelText("Title"), { target: { value: "T" } })
  fireEvent.click(screen.getByRole("button", { name: "Start run" }))
  const busy = await screen.findByRole("button", { name: "Starting…" }) as HTMLButtonElement
  expect(busy.disabled).toBe(true)
  release()
  await waitFor(() => expect(onStarted).toHaveBeenCalledWith(2, "k"))
})
