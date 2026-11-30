import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import golden from "../../../tests/fixtures/jira-to-mr.editor.yaml?raw"
import fixtureJson from "../../../tests/fixtures/jira-to-mr.json"
import { App } from "../App"
import { EditorView } from "./EditorView"

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

const FILE = ".claude/pipelines/jira-to-mr.yaml"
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
const base = {
  "GET /pipelines/file": { body: { file: FILE, yaml: "x", etag: "e1", pipeline: fixtureJson } },
  "GET /api/agents": { body: [{ name: "claude-code", label: "Claude Code", available: true, reason: "" }] },
}
const yamlText = () => [...document.querySelectorAll("pre.yaml .l")].map((l) => l.textContent).join("\n") + "\n"
const chip = () => document.querySelector("[data-f=savedstate]")!.textContent

async function openAndEdit(onDirtyChange = vi.fn()) {
  render(<EditorView projectKey="k" projectName="demo" file={FILE} lineColor="sky" onDirtyChange={onDirtyChange} onClose={() => {}} />)
  fireEvent.click(await screen.findByRole("button", { name: "01 Fetch ticket" }))
  fireEvent.change(screen.getByLabelText("Instructions"), { target: { value: "Read the ticket twice" } })
}

test("editing a station updates the YAML and marks unsaved", async () => {
  mockFetch(base)
  render(<EditorView projectKey="k" projectName="demo" file={FILE} lineColor="sky" onDirtyChange={() => {}} onClose={() => {}} />)
  await screen.findByRole("button", { name: "01 Fetch ticket" })
  expect(chip()).toBe("Saved")
  fireEvent.click(screen.getByRole("button", { name: "01 Fetch ticket" }))
  fireEvent.change(screen.getByLabelText("Instructions"), { target: { value: "Read the ticket twice" } })
  expect(yamlText()).toContain("    prompt: Read the ticket twice\n")
  expect(chip()).toBe("Unsaved changes")
})

test("save posts the visible YAML and shows saved", async () => {
  const calls = mockFetch({ ...base, "PUT /pipelines": { body: { file: FILE, etag: "e2" } } })
  await openAndEdit()
  const shown = yamlText()
  fireEvent.click(screen.getByRole("button", { name: "Save pipeline" }))
  await waitFor(() => expect(chip()).toBe("Saved to .claude/pipelines/"))
  const put = calls.find((c) => c.method === "PUT")!
  expect(put.body).toEqual({ file: FILE, yaml: shown, etag: "e1" })
})

test("shows conflict and keeps edits", async () => {
  mockFetch({ ...base, "PUT /pipelines": { status: 409, body: { error: "This file changed on disk since you opened it." } } })
  await openAndEdit()
  fireEvent.click(screen.getByRole("button", { name: "Save pipeline" }))
  await screen.findByText("This file changed on disk since you opened it.")
  expect((screen.getByLabelText("Instructions") as HTMLTextAreaElement).value).toBe("Read the ticket twice")
  expect(screen.getByRole("button", { name: "Discard changes" })).toBeTruthy()
  expect(screen.getByRole("button", { name: "Save pipeline" })).toBeTruthy()
})

test("422 highlights the reported line", async () => {
  // line 11 is doc-review's "name:" line (fetch-ticket is lines 6-9)
  mockFetch({ ...base, "PUT /pipelines": { status: 422, body: { error: "something is wrong here", line: 11 } } })
  await openAndEdit()
  fireEvent.click(screen.getByRole("button", { name: "Save pipeline" }))
  await screen.findByText(/something is wrong here/)
  const lines = document.querySelectorAll("pre.yaml .l")
  expect(lines[10].classList.contains("bad")).toBe(true)
  expect(screen.getByRole("heading", { name: "Station 02" })).toBeTruthy()
})

test("a file that fails to load opens read-only with its YAML and the message", async () => {
  mockFetch({ ...base, "GET /pipelines/file": { status: 422, body: { error: "steps: field required", line: 2, yaml: "name: X\nstep: []\n" } } })
  render(<EditorView projectKey="k" projectName="demo" file={FILE} lineColor="sky" onDirtyChange={() => {}} onClose={() => {}} />)
  await screen.findByText(/steps: field required/)
  expect(yamlText()).toBe("name: X\nstep: []\n")
  expect(screen.queryByRole("button", { name: "Save pipeline" })).toBeNull()
})

test("guards unsaved changes", async () => {
  mockFetch(base)
  const add = vi.spyOn(window, "addEventListener")
  const onDirty = vi.fn()
  await openAndEdit(onDirty)
  expect(onDirty).toHaveBeenLastCalledWith(true)
  expect(add.mock.calls.some(([t]) => t === "beforeunload")).toBe(true)
  cleanup()

  mockFetch({
    ...base,
    "GET /api/projects/k/pipelines": { body: { pipelines: [{ file: FILE, name: "Jira to MR", default: true, agent: "claude-code", steps: [] }], errors: [] } },
    "GET /api/projects": { body: [{ key: "k", path: "/p/demo", name: "demo", line_index: 0 }] },
    "GET /api/home": { body: { lines: [{ key: "k", name: "demo", path: "/p/demo", line_index: 0, git: true, pipelines: [], run: null }], recent: [] } },
  })
  vi.stubGlobal("EventSource", class { static CONNECTING = 0; static CLOSED = 2; close() {} })
  render(<App />)
  fireEvent.click(await screen.findByText("No runs yet")) // the row opens the project page
  fireEvent.click(await screen.findByRole("button", { name: "Edit Jira to MR" }))
  fireEvent.click(await screen.findByRole("button", { name: "01 Fetch ticket" }))
  fireEvent.change(screen.getByLabelText("Instructions"), { target: { value: "Read the ticket twice" } })
  fireEvent.click(screen.getByRole("button", { name: /All lines/ }))
  const held = await screen.findByText("You have unsaved changes.")
  expect(document.activeElement).toBe(held.closest(".unsaved"))
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }))
  expect(screen.queryByText("You have unsaved changes.")).toBeNull()
  expect((screen.getByLabelText("Instructions") as HTMLTextAreaElement).value).toBe("Read the ticket twice")
})

const open = (file: string | null = FILE) =>
  render(<EditorView projectKey="k" projectName="demo" file={file} lineColor="sky" onDirtyChange={() => {}} onClose={() => {}} />)
const REWRITE = "Saving rewrites this file in the editor's layout. Comments are not kept."

test("a parallel group of 3 or more opens read-only", async () => {
  const j = structuredClone(fixtureJson) as any
  const g = j.steps.find((s: any) => "parallel" in s)
  g.parallel.push({ ...g.parallel[1], id: "lint", name: "Lint" })
  mockFetch({ ...base, "GET /pipelines/file": { body: { file: FILE, yaml: "name: X\n", etag: "e1", pipeline: j } } })
  open()
  await screen.findByText("This pipeline runs 3 or more stations at the same time. Edit it in a text editor.")
  expect(yamlText()).toBe("name: X\n")
  expect(screen.queryByRole("button", { name: "Save pipeline" })).toBeNull()
})

test("a file whose agent doesn't match its folder opens read-only", async () => {
  const file = ".codex/pipelines/jira-to-mr.yaml"
  mockFetch({ ...base, "GET /pipelines/file": { body: { file, yaml: "name: X\n", etag: "e1", pipeline: fixtureJson } } })
  open(file)
  await screen.findByText("This file's agent (claude-code) doesn't match its folder (.codex/pipelines). Edit it in a text editor.")
  expect(screen.queryByRole("button", { name: "Save pipeline" })).toBeNull()
})

test("a file that can't be read as text opens read-only with just the message", async () => {
  mockFetch({ ...base, "GET /pipelines/file": { status: 422, body: { error: "cannot read file: bad utf-8", line: null, yaml: null } } })
  open()
  await screen.findByText("cannot read file: bad utf-8")
  expect(document.querySelector("pre.yaml")).toBeNull()
  expect(screen.queryByRole("button", { name: "Save pipeline" })).toBeNull()
})

test("warns that saving rewrites a hand-written file, not one in the editor's layout", async () => {
  mockFetch(base) // yaml "x" differs from what the editor writes
  open()
  await screen.findByText(REWRITE)
  cleanup()
  mockFetch({ ...base, "GET /pipelines/file": { body: { file: FILE, yaml: golden, etag: "e1", pipeline: fixtureJson } } })
  open()
  await screen.findByRole("button", { name: "01 Fetch ticket" })
  expect(screen.queryByText(REWRITE)).toBeNull()
})

test("the note goes away once saved", async () => {
  mockFetch({ ...base, "PUT /pipelines": { body: { file: FILE, etag: "e2" } } })
  open()
  await screen.findByText(REWRITE)
  fireEvent.click(screen.getByRole("button", { name: "Save pipeline" }))
  await waitFor(() => expect(chip()).toBe("Saved to .claude/pipelines/"))
  expect(screen.queryByText(REWRITE)).toBeNull()
})

test("discard asks first when there are unsaved changes", async () => {
  const calls = mockFetch(base)
  await openAndEdit()
  const gets = () => calls.filter((c) => c.url.includes("/pipelines/file")).length
  fireEvent.click(screen.getByRole("button", { name: "Discard changes" }))
  const bar = await screen.findByText("Discard your changes?")
  const box = bar.closest(".unsaved") as HTMLElement
  expect(document.activeElement).toBe(box)
  fireEvent.click(within(box).getByRole("button", { name: "Keep editing" }))
  expect(screen.queryByText("Discard your changes?")).toBeNull()
  expect((screen.getByLabelText("Instructions") as HTMLTextAreaElement).value).toBe("Read the ticket twice")
  expect(gets()).toBe(1)
  fireEvent.click(screen.getByRole("button", { name: "Discard changes" }))
  fireEvent.click(within(screen.getByText("Discard your changes?").closest(".unsaved") as HTMLElement).getByRole("button", { name: "Discard changes" }))
  await waitFor(() => expect(gets()).toBe(2))
  await waitFor(() => expect(chip()).toBe("Saved"))
})

test("edit mode labels the map and each +", async () => {
  mockFetch(base)
  open()
  await screen.findByRole("button", { name: "01 Fetch ticket" })
  expect(screen.getByRole("group", { name: "Pipeline being edited" })).toBeTruthy()
  expect(screen.getByRole("button", { name: "Insert a station after 01 Fetch ticket" })).toBeTruthy()
  // after a pair, the + names the pair's last station
  expect(screen.getByRole("button", { name: "Insert a station after 07 Write tests" })).toBeTruthy()
})

test("discard bar closes when the edit is undone", async () => {
  mockFetch(base)
  await openAndEdit()
  fireEvent.click(screen.getByRole("button", { name: "Discard changes" }))
  expect(screen.getByText("Discard your changes?")).toBeTruthy()
  const original = fixtureJson.steps[0] as { prompt: string }
  fireEvent.change(screen.getByLabelText("Instructions"), { target: { value: original.prompt } })
  expect(screen.queryByText("Discard your changes?")).toBeNull()
})

test("the toast's Review button asks before discarding unsaved pipeline edits", async () => {
  let ask: unknown = null
  const line = () => ({ key: "k", name: "demo", path: "/p/demo", line_index: 0, git: true, pipelines: [],
    run: ask ? { id: 7, title: "t", pipeline_file: FILE, branch: null, status: "waiting", started_at: 1, ended_at: null, cost_usd: 0, mini: "w", ask, running: [], resume_from: null } : null })
  mockFetch({
    ...base,
    "GET /api/projects/k/pipelines": { body: { pipelines: [{ file: FILE, name: "Jira to MR", default: true, agent: "claude-code", steps: [] }], errors: [] } },
    "GET /api/projects": { body: [{ key: "k", path: "/p/demo", name: "demo", line_index: 0 }] },
    "GET /api/home": { get body() { return { lines: [line()], recent: [] } } } as any,
  })
  vi.stubGlobal("EventSource", class { static CONNECTING = 0; static CLOSED = 2; close() {} })
  render(<App />)
  fireEvent.click(await screen.findByText("No runs yet"))
  fireEvent.click(await screen.findByRole("button", { name: "Edit Jira to MR" }))
  fireEvent.click(await screen.findByRole("button", { name: "01 Fetch ticket" }))
  fireEvent.change(screen.getByLabelText("Instructions"), { target: { value: "Read the ticket twice" } })
  ask = { ask_id: "a1", kind: "gate", step_id: "s", no: "05", name: "Sign-off", tool: null }
  window.dispatchEvent(new Event("focus")) // home refetches and sees the new ask
  fireEvent.click(await screen.findByRole("button", { name: "Review" }))
  await screen.findByText("You have unsaved changes.")
  expect((screen.getByLabelText("Instructions") as HTMLTextAreaElement).value).toBe("Read the ticket twice")
})

test("a new pipeline starts with the project's agent", async () => {
  mockFetch({ ...base, "GET /settings": { body: { agent: "codex", linked: [] } } })
  render(<EditorView projectKey="k" projectName="demo" file={null} defaultAgent="codex" lineColor="sky" onDirtyChange={() => {}} onClose={() => {}} />)
  await waitFor(() => expect(yamlText()).toContain("agent: codex"))
  expect(document.body.textContent).toContain(".codex/pipelines/")
})

test("Run inputs panel edits pipeline inputs, and an input step saves as type: input", async () => {
  const calls = mockFetch({ ...base, "PUT /pipelines": { body: { file: FILE, etag: "e2" } } })
  render(<EditorView projectKey="k" projectName="demo" file={FILE} lineColor="sky" onDirtyChange={() => {}} onClose={() => {}} />)
  await screen.findByRole("button", { name: "01 Fetch ticket" })
  const panel = screen.getByRole("region", { name: "Run inputs" })
  expect(within(panel).getByText("Fields on the Start run form.")).toBeTruthy()
  fireEvent.click(within(panel).getByRole("button", { name: "Add field" }))
  expect(yamlText()).toContain("inputs:\n  - id: field\n    label: New field\n    kind: text\n")
  fireEvent.click(screen.getByRole("button", { name: "01 Fetch ticket" }))
  fireEvent.click(within(screen.getByRole("group", { name: "Type" })).getByRole("button", { name: "Input" }))
  expect(yamlText()).toContain("type: input")
  fireEvent.click(screen.getByRole("button", { name: "Save pipeline" }))
  await waitFor(() => expect(chip()).toBe("Saved to .claude/pipelines/"))
  expect(calls.find((c) => c.method === "PUT")!.body.yaml).toContain("type: input")
})
