import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { SettingsView } from "./SettingsView"

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const DEFAULTS: Record<string, Reply> = {
  "GET /alerts": { body: { hooks: [], events: ["gate"], default_events: ["gate"] } },
  "GET /shared": { body: { url: "", set: false, me: null, repo: null, members: [], error: "" } },
}

// Copied from EditorView.test.tsx
type Reply = { status?: number; body: unknown }
function mockFetch(routes: Record<string, Reply | (() => Reply)>) {
  const calls: { method: string; url: string; body: any }[] = []
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET"
    calls.push({ method, url, body: init.body ? JSON.parse(String(init.body)) : null })
    const all = { ...routes, ...DEFAULTS }  // the alerts and shared cards ask too
    const hit = Object.entries(all).find(([k]) => { const [m, p] = k.split(" "); return m === method && url.includes(p) })
    if (!hit) return new Response(JSON.stringify({ error: "no route" }), { status: 404 })
    const r = typeof hit[1] === "function" ? hit[1]() : hit[1]
    return new Response(JSON.stringify(r.body), { status: r.status ?? 200 })
  }))
  return calls
}

const project = { key: "k", path: "C:/code/broker-buddy", name: "broker-buddy", line_index: 0 }
const fe = { path: "C:/code/broker-frontend", shown: "../broker-frontend", name: "broker-frontend", access: "ask",
  source: "From CLAUDE.md, line 14", quote: "The frontend lives in ../broker-frontend" }
const AGENTS = [
  { name: "claude-code", label: "Claude Code", available: true, reason: "C:/bin/claude.exe" },
  { name: "codex", label: "Codex", available: false, reason: "codex was not found on PATH" },
  { name: "github-copilot", label: "GitHub Copilot", available: true, reason: "C:/bin/copilot.cmd" },
]

test("agents with installed check; picking one saves it; a folder's access is set", async () => {
  const calls = mockFetch({
    "GET /api/agents": { body: AGENTS },
    "GET /api/machines": { body: [] },
    "GET /settings": { body: { agent: "claude-code", linked: [fe] } },
    "PUT /agent": { body: { agent: "codex" } },
    "PUT /linked": { body: { ...fe, access: "read" } },
  })
  const onAgentChange = vi.fn()
  render(<SettingsView project={project} onAgentChange={onAgentChange} />)
  const codex = await screen.findByRole("radio", { name: /Codex/ })
  await screen.findByText("Not found on PATH")
  expect(screen.getAllByText("Found on this machine")).toHaveLength(2)
  await waitFor(() => expect(screen.getByRole("radio", { name: /Claude Code/ }).getAttribute("aria-checked")).toBe("true"))
  fireEvent.click(codex)
  await waitFor(() => expect(onAgentChange).toHaveBeenCalledWith("codex"))
  expect(codex.getAttribute("aria-checked")).toBe("true")
  expect(calls.find(c => c.method === "PUT" && c.url.endsWith("/agent"))!.body).toEqual({ agent: "codex" })
  screen.getByText('From CLAUDE.md, line 14: "The frontend lives in ../broker-frontend"')
  screen.getByText(/Codex and Copilot can still read folders set to Never allow, and secret files such as \.env: Workbench can't stop them reading\./)
  const sel = screen.getByLabelText("Access for ../broker-frontend") as HTMLSelectElement
  expect([...sel.options].map(o => o.text)).toEqual(["Ask each time", "Always allow, read only", "Always allow, read and write", "Never allow"])
  fireEvent.change(sel, { target: { value: "read" } })
  await waitFor(() => expect((screen.getByLabelText("Access for ../broker-frontend") as HTMLSelectElement).value).toBe("read"))
  expect(calls.find(c => c.url.endsWith("/linked"))!.body).toEqual({ path: fe.path, access: "read" })
})

test("adding a folder shows the server's refusal, then adds it", async () => {
  let n = 0
  mockFetch({
    "GET /api/agents": { body: [] },
    "GET /api/machines": { body: [] },
    "GET /settings": { body: { agent: "claude-code", linked: [] } },
    "PUT /linked": () => (++n === 1 ? { status: 400, body: { error: "Folder not found: ../nope" } }
      : { body: { path: "C:/code/contracts", shown: "../contracts", name: "contracts", access: "ask", source: "Added by you", quote: null } }),
  })
  render(<SettingsView project={project} />)
  await screen.findByText("No linked folders yet.")
  fireEvent.click(screen.getByRole("button", { name: "Add a folder…" }))
  fireEvent.change(screen.getByLabelText("Folder path"), { target: { value: "../nope" } })
  fireEvent.click(screen.getByRole("button", { name: "Add" }))
  expect((await screen.findByRole("alert")).textContent).toBe("Folder not found: ../nope")
  fireEvent.change(screen.getByLabelText("Folder path"), { target: { value: "../contracts" } })
  fireEvent.click(screen.getByRole("button", { name: "Add" }))
  await screen.findByText("../contracts")
  screen.getByText("Added by you")
  expect(screen.queryByLabelText("Folder path")).toBeNull()
})
