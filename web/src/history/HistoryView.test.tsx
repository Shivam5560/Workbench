import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import type { AuditLine, RunSummary } from "../api"
import { HistoryView } from "./HistoryView"

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

const project = { key: "p1", path: "C:/code/broker-buddy", name: "broker-buddy", line_index: 0 }
const at = (d: number, h: number, m = 0) => new Date(2026, 10, d, h, m).getTime() / 1000
const run = (o: Partial<RunSummary>): RunSummary => ({
  id: 1, title: "t", pipeline_file: ".claude/pipelines/jira-to-mr.yaml", branch: null, status: "done", started_at: at(25, 9),
  ended_at: at(25, 9, 12), cost_usd: 1, mini: "dddd", ask: null, running: [], resume_from: null, ...o,
})
const RUNS: RunSummary[] = [
  run({ id: 27, title: "Fee cap before FX", status: "waiting", started_at: at(27, 10, 8), ended_at: null, cost_usd: 0.91, mini: "ddrawww",
        ask: { ask_id: "a", kind: "gate", step_id: "x", no: "05", name: "Spec review", tool: null } }),
  run({ id: 26, title: "Retry on 503", status: "failed", started_at: at(26, 16, 40), ended_at: at(26, 17, 5), cost_usd: 2.5, mini: "ddddddfww",
        resume_from: { id: "run-tests", no: "08", name: "Run tests" } }),
  run({ id: 25, title: "Audit export", status: "done", started_at: at(24, 14, 20), ended_at: at(24, 14, 52), cost_usd: 1.25, mini: "ddddd" }),
]
const AUDIT: AuditLine[] = [
  { ts: at(27, 10, 8), cls: "sys", who: "Workbench", text: "Run started from jira-to-mr.yaml", note: null },
  { ts: at(27, 10, 20), cls: "you", who: "You", text: "Approved 05 Spec review", note: "Retry only on 503, not on 504." },
]

function mock(over: Record<string, unknown> = {}) {
  const calls: { method: string; url: string; body: any }[] = []
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET"
    calls.push({ method, url, body: init.body ? JSON.parse(String(init.body)) : null })
    const key = `${method} ${url.replace(/\?.*/, "")}`
    const hit = key in over ? over[key] : null
    if (hit instanceof Response) return hit
    const body = hit ?? (method === "GET" && url.endsWith("/runs") ? { runs: RUNS, storage_bytes: 38 * 2 ** 20, transcript_days: 30 }
      : url.endsWith("/audit") ? AUDIT : method === "PUT" ? { transcript_days: 7 } : { run_id: 99, queue_position: 0 })
    return new Response(JSON.stringify(body))
  }))
  return calls
}
const show = async (onOpenRun = vi.fn()) => {
  render(<HistoryView project={project} tick={0} onOpenRun={onOpenRun} />)
  await screen.findByText("Run 26 · Retry on 503")
  return onOpenRun
}
const rows = () => [...document.querySelectorAll("tbody tr")]

test("lists runs with mini map, cost and outcome", async () => {
  mock(); await show()
  expect(rows()).toHaveLength(3)
  expect(document.querySelectorAll("tbody svg.mini")).toHaveLength(3)
  expect(document.querySelector(".oc.ask")!.textContent).toBe("Your turn")
  expect(document.querySelector(".oc.fail")!.textContent).toBe("Failed at 08")
  expect(document.querySelector(".oc.ok")!.textContent).toBe("Finished")
  expect(screen.getByText("$2.50")).toBeTruthy()
  expect(screen.getByText(/3 runs since .* · \$4\.66 in total/)).toBeTruthy()
  expect(rows()[0].getAttribute("aria-selected")).toBe("true")
})

test("filters Not finished and Finished", async () => {
  mock(); await show()
  fireEvent.click(screen.getByRole("button", { name: "Not finished" }))
  expect(rows().map(r => r.textContent)).toEqual([expect.stringContaining("Run 27"), expect.stringContaining("Run 26")])
  fireEvent.click(screen.getByRole("button", { name: "Finished" }))
  expect(rows()).toHaveLength(1)
  expect(screen.getByText(/3 runs since/)).toBeTruthy() // the foot counts every run
  expect(screen.getByRole("button", { name: "Finished" }).getAttribute("aria-pressed")).toBe("true")
})

test("failed run offers Resume from its station and opens it", async () => {
  const calls = mock(); const open = await show()
  fireEvent.click(rows()[1])
  fireEvent.click(await screen.findByRole("button", { name: "Resume from 08 Run tests" }))
  await waitFor(() => expect(open).toHaveBeenCalledWith(26))
  expect(calls.some(c => c.method === "POST" && c.url.endsWith("/api/runs/26/resume-from"))).toBe(true)
})

test("finished run offers Run again", async () => {
  const calls = mock(); const open = await show()
  fireEvent.keyDown(rows()[2], { key: "Enter" })
  fireEvent.click(await screen.findByRole("button", { name: "Run again" }))
  await waitFor(() => expect(open).toHaveBeenCalledWith(99))
  expect(calls.some(c => c.url.endsWith("/api/runs/25/again"))).toBe(true)
})

test("a 409 shows above the actions", async () => {
  mock({ "POST /api/runs/25/again": new Response(JSON.stringify({ error: "Already running." }), { status: 409 }) })
  const open = await show()
  fireEvent.click(rows()[2])
  fireEvent.click(await screen.findByRole("button", { name: "Run again" }))
  expect((await screen.findByText("Already running.")).className).toContain("err")
  expect(open).not.toHaveBeenCalled()
})

test("audit shows who, text and note", async () => {
  mock(); await show()
  const tl = await waitFor(() => { const t = document.querySelector("ol.tl")!; expect(t.textContent).toContain("Approved"); return t })
  const li = within(tl as HTMLElement).getByText(/Approved 05 Spec review/).closest("li")!
  expect(li.className).toBe("t-you")
  expect(li.querySelector(".who")!.textContent).toBe("You")
  expect(li.querySelector("q")!.textContent).toBe("Retry only on 503, not on 504.")
  expect(li.querySelector("time")!.textContent).toBe("10:20")
})

test("retention select saves the setting", async () => {
  const calls = mock(); await show()
  fireEvent.change(screen.getByLabelText("How long to keep transcripts"), { target: { value: "7" } })
  await waitFor(() => expect(calls.find(c => c.method === "PUT")?.body).toEqual({ transcript_days: 7 }))
  expect(screen.getByText("Storage for this project: 38 MB")).toBeTruthy()
})

test("no red outside your turn", async () => {
  mock(); await show()
  const fail = document.querySelector(".oc.fail") as HTMLElement
  expect(fail.className).not.toMatch(/red|signal/); expect(fail.getAttribute("style") ?? "").not.toMatch(/red|signal/)
  expect(document.querySelector("tbody .pa")).toBeTruthy() // the asking station pings; that red is the ask's
})

test("an empty line says so", async () => {
  mock({ "GET /api/projects/p1/runs": { runs: [], storage_bytes: 0, transcript_days: 30 } })
  render(<HistoryView project={project} tick={0} onOpenRun={vi.fn()} />)
  expect(await screen.findByText("No runs on this line yet.")).toBeTruthy()
})

test("a failed run that cannot be resumed offers Run again", async () => {
  mock({ "GET /api/projects/p1/runs": { runs: [run({ id: 30, title: "Broken", status: "failed", resume_from: null })], storage_bytes: 0, transcript_days: 30 } })
  render(<HistoryView project={project} tick={0} onOpenRun={vi.fn()} />)
  await screen.findByRole("heading", { name: "Run 30 · Broken" })
  expect(screen.getByRole("button", { name: "Run again" })).toBeTruthy()
  expect(screen.queryByRole("button", { name: /Resume from/ })).toBeNull()
})

test("a retention value outside the choices still shows in the select", async () => {
  mock({ "GET /api/projects/p1/runs": { runs: RUNS, storage_bytes: 0, transcript_days: 45 } })
  await show()
  const sel = screen.getByLabelText("How long to keep transcripts") as HTMLSelectElement
  expect(sel.value).toBe("45")
  expect([...sel.options].map(o => o.textContent)).toEqual(["7 days", "14 days", "30 days", "45 days", "90 days"])
})
