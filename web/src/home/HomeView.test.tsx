import { act } from "react"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import type { HomeJson, RunSummary } from "../api"
import { App } from "../App"
import { hhmm } from "../history/when"
import { snapshot } from "../run/testData"

class FakeES {
  static CONNECTING = 0; static OPEN = 1; static CLOSED = 2
  static instances: FakeES[] = []
  readyState = 0
  onopen: (() => void) | null = null
  onmessage: ((m: { data: string }) => void) | null = null
  onerror: (() => void) | null = null
  constructor(readonly url: string) { FakeES.instances.push(this) }
  close() { this.readyState = 2 }
  open() { this.readyState = 1; act(() => this.onopen?.()) }
  emit(d: unknown) { act(() => this.onmessage?.({ data: JSON.stringify(d) })) }
  fail(readyState: number) { this.readyState = readyState; act(() => this.onerror?.()) }
}
const es = () => FakeES.instances[0]

beforeEach(() => { FakeES.instances = []; sessionStorage.clear(); vi.stubGlobal("EventSource", FakeES) })
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

const NOW = Date.now() / 1000
const pipe = { file: ".claude/pipelines/jira-to-mr.yaml", name: "Jira to MR", default: true, agent: "claude-code" }
const run = (o: Partial<RunSummary>): RunSummary => ({
  id: 1, title: "t", pipeline_file: pipe.file, branch: null, status: "running", started_at: NOW - 125, ended_at: null, cost_usd: 0,
  mini: "ddrww", ask: null, running: [], resume_from: null, ...o,
})
const HOME: HomeJson = {
  lines: [
    { key: "ai", name: "ai-service", path: "C:/code/ai-service", line_index: 1, git: true, agent: "claude-code", pipelines: [{ ...pipe, file: "pr-summary.yaml" }],
      run: run({ id: 112, title: "Summarise merged PRs", running: [{ no: "03", name: "Draft summary" }] }) },
    { key: "bb", name: "broker-buddy", path: "C:/code/broker-buddy", line_index: 0, git: true, agent: "claude-code", pipelines: [pipe],
      run: run({ id: 27, title: "Fee cap before FX", status: "waiting", mini: "ddawww",
        ask: { ask_id: "a", kind: "gate", step_id: "x", no: "05", name: "Spec review", tool: null } }) },
    { key: "pay", name: "payments-batch", path: "D:/batch/payments", line_index: 3, git: false, agent: "claude-code", pipelines: [], run: null },
  ],
  recent: [
    { ts: NOW - 30, cls: "you", who: "You", text: "Approved 05 Spec review on run 27", note: null, project: "broker-buddy" },
    { ts: NOW - 20 * 86400, cls: "sys", who: "Workbench", text: "Opened payments-batch", note: null, project: null },
  ],
}
const PROJECTS = HOME.lines.map(l => ({ key: l.key, path: l.path, name: l.name, line_index: l.line_index }))

function mock(over: { home?: HomeJson; agents?: unknown } = {}) {
  const calls: { method: string; url: string }[] = []
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET"
    calls.push({ method, url })
    const body = url.includes("/api/home") ? (over.home ?? HOME)
      : /\/api\/runs\/\d+$/.test(url) ? snapshot()
      : url.includes("/api/agents") ? (over.agents ?? [{ name: "claude-code", label: "Claude Code", available: true, reason: "" }])
      : url.includes("/pipelines") ? { pipelines: [], errors: [] }
      : url.includes("/api/projects") ? PROJECTS : {}
    return new Response(JSON.stringify(body))
  }))
  return calls
}
const homeGets = (calls: { url: string }[]) => calls.filter(c => c.url.includes("/api/home")).length
const rows = () => [...document.querySelectorAll<HTMLElement>(".lrow")]
const show = async () => { const calls = mock(); render(<App />); await screen.findByText("Run 27 · Fee cap before FX"); return calls }

test("home lists lines with need-you first and counts them", async () => {
  await show()
  expect(rows().map(r => r.querySelector(".who b")!.textContent)).toEqual(["broker-buddy", "ai-service", "payments-batch"])
  expect(rows()[0].classList.contains("need")).toBe(true)
  expect(rows()[1].classList.contains("need")).toBe(false)
  expect(rows()[0].dataset.line).toBe("sky")
  const sum = document.querySelector(".sumline")!
  expect(sum.textContent).toBe("1 needs you1 running3 lines open")
  expect(sum.querySelector(".r")!.textContent).toBe("1 needs you")
  expect(within(rows()[0]).getByText("Your turn")).toBeTruthy()
  expect(within(rows()[0]).getByText("05 Spec review is ready for your sign-off")).toBeTruthy()
  expect(within(rows()[1]).getByText("03 Draft summary · 2:05 so far")).toBeTruthy()
  expect(rows()[0].querySelector("svg.mini")).toBeTruthy()
  expect([...rows()[0].querySelectorAll(".chip")].map(c => c.textContent)).toEqual(["Claude Code", "git", "jira-to-mr"])
  expect([...rows()[2].querySelectorAll(".chip")].map(c => c.textContent)).toEqual(["Claude Code", "no git", "no pipeline yet"])
  expect(within(rows()[2]).getByText("No runs yet")).toBeTruthy()
  // the sidebar: the "All lines" count, and the Your turn pill on the asking line only
  expect(screen.getByRole("button", { name: /All lines/ }).querySelector(".pill")!.textContent).toBe("1")
  const side = (name: string) => [...document.querySelectorAll<HTMLElement>(".side .nav")].find(b => b.title === name)!.querySelector(".pill")!
  expect(side("broker-buddy").classList.contains("off")).toBe(false)
  expect(side("ai-service").classList.contains("off")).toBe(true)
})

test("a line without pipelines offers Create a pipeline", async () => {
  await show()
  expect(within(rows()[0]).queryByRole("button", { name: "Create a pipeline" })).toBeNull()
  fireEvent.click(within(rows()[2]).getByRole("button", { name: "Create a pipeline" }))
  await waitFor(() => expect(document.querySelector(".view.ed")).toBeTruthy())
  expect(screen.queryByRole("heading", { name: "Start a run on payments-batch" })).toBeNull() // the row's own click did not also fire
})

test("row opens its run, or the project page when it has none", async () => {
  await show()
  fireEvent.click(rows()[1])
  await waitFor(() => expect(JSON.parse(sessionStorage.getItem("workbench.run")!)).toEqual({ id: 112, key: "ai" }))
  fireEvent.click(screen.getByRole("button", { name: /All lines/ }))
  await waitFor(() => expect(rows()).toHaveLength(3))
  fireEvent.keyDown(rows().find(r => r.textContent!.includes("payments-batch"))!, { key: "Enter" })
  await screen.findByRole("heading", { name: "Start a run on payments-batch" })
})

test("recent activity shows who and project", async () => {
  await show()
  const items = [...document.querySelectorAll(".tl li")]
  expect(items).toHaveLength(2)
  expect(items[0].textContent).toContain("You · broker-buddy")
  expect(items[0].textContent).toContain("Approved 05 Spec review on run 27")
  expect(items[0].querySelector("time")!.textContent).toBe(hhmm(NOW - 30))
  expect(items[1].querySelector(".who")!.textContent).toBe("Workbench")
  expect(items[1].querySelector("time")!.textContent).not.toBe(hhmm(NOW - 20 * 86400)) // an older day carries its day word
  screen.getByText("Recent across all lines")
})

test("shows reconnecting and refreshes on reconnect", async () => {
  const calls = await show()
  es().open()
  await screen.findByText("Claude Code connected")
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] })
  es().fail(FakeES.CONNECTING)
  expect(screen.getByText("Reconnecting…")).toBeTruthy()
  act(() => { vi.advanceTimersByTime(30_000) })
  expect(screen.getByText("Can't reach Workbench. Is it still running in your terminal?")).toBeTruthy()
  vi.useRealTimers()
  const before = homeGets(calls)
  es().open()
  await screen.findByText("Claude Code connected")
  await waitFor(() => expect(homeGets(calls)).toBe(before + 1))
})

test("an event refetches home once per burst", async () => {
  const calls = await show()
  es().open()
  await waitFor(() => expect(homeGets(calls)).toBeGreaterThan(1))
  const before = homeGets(calls)
  for (let i = 0; i < 5; i++) es().emit({ seq: i })
  expect(homeGets(calls)).toBe(before)
  await waitFor(() => expect(homeGets(calls)).toBe(before + 1))
  await new Promise(r => setTimeout(r, 400))
  expect(homeGets(calls)).toBe(before + 1)
})

test("sidebar foot says Claude Code not found when unavailable", async () => {
  mock({ agents: [{ name: "claude-code", label: "Claude Code", available: false, reason: "not on PATH" }] })
  render(<App />)
  await screen.findByText("Claude Code not found")
  expect(document.querySelector(".foot i")!.classList.contains("off")).toBe(true)
})

test("Open with an empty box shows the folder dialog and opens the chosen folder", async () => {
  const calls = mock()
  const base = fetch as unknown as (u: string, i?: RequestInit) => Promise<Response>
  const posted: string[] = []
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    if (url.includes("/api/pick-folder")) { calls.push({ method: "POST", url }); return new Response(JSON.stringify({ path: "C:/code/new" })) }
    if (url.endsWith("/api/projects") && init.method === "POST") {
      posted.push(JSON.parse(String(init.body)).path)
      return new Response(JSON.stringify({ key: "new", path: "C:/code/new", name: "new", line_index: 4 }))
    }
    return base(url, init)
  }))
  render(<App />)
  await screen.findByText("Run 27 · Fee cap before FX")
  fireEvent.click(screen.getByRole("button", { name: "Open" }))
  await waitFor(() => expect(posted).toEqual(["C:/code/new"]))
  expect(calls.some(c => c.url.includes("/api/pick-folder"))).toBe(true)
})

test("cancelling the folder dialog opens nothing", async () => {
  mock()
  const base = fetch as unknown as (u: string, i?: RequestInit) => Promise<Response>
  const posted: string[] = []
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    if (url.includes("/api/pick-folder")) return new Response(JSON.stringify({ path: null }))
    if (url.endsWith("/api/projects") && init.method === "POST") posted.push("x")
    return base(url, init)
  }))
  render(<App />)
  await screen.findByText("Run 27 · Fee cap before FX")
  fireEvent.click(screen.getByRole("button", { name: "Open" }))
  await new Promise(r => setTimeout(r, 20))
  expect(posted).toEqual([])
  expect(screen.queryByRole("alert")).toBeNull()
})
