import { expect, test } from "vitest"
import type { HomeJson, RunSummary } from "../api"
import { homeStatus } from "./status"

type Line = HomeJson["lines"][number]
const NOW = 10_000
const pipe = { file: "a.yaml", name: "A", default: true, agent: "claude-code" }
const run = (o: Partial<RunSummary>): RunSummary => ({
  id: 7, title: "t", pipeline_file: "a.yaml", branch: null, status: "done", started_at: NOW - 125, ended_at: NOW - 7200, cost_usd: 0.94,
  mini: "dd", ask: null, running: [], resume_from: null, ...o,
})
const ask = (kind: any, tool: string | null = null) => ({ ask_id: "x", kind, step_id: "s", no: "05", name: "Spec review", tool })
const line = (r: RunSummary | null, pipelines = [pipe]): Line => ({ key: "k", name: "k", path: "/k", line_index: 0, git: true, agent: "claude-code", pipelines, run: r })
const st = (r: RunSummary | null, pipelines = [pipe]) => homeStatus(line(r, pipelines), NOW)

test("homeStatus copy", () => {
  expect(st(run({ status: "waiting", ask: ask("gate") }))).toEqual({ cls: "red", words: "Your turn", sub: "05 Spec review is ready for your sign-off", createPipeline: false })
  expect(st(run({ status: "waiting", ask: ask("permission", "Bash") })).sub).toBe("05 Spec review is asking to run a command")
  expect(st(run({ status: "waiting", ask: ask("permission", null) })).sub).toBe("05 Spec review is asking to run a command")
  expect(st(run({ status: "waiting", ask: ask("permission", "Edit") })).sub).toBe("05 Spec review is asking to use Edit")
  expect(st(run({ status: "waiting", ask: ask("check_failed") })).sub).toBe("05 Spec review failed")
  expect(st(run({ status: "waiting", ask: ask("folder", "Read") })).sub).toBe("05 Spec review wants to read a linked folder")
  expect(st(run({ status: "waiting", ask: { ...ask("folder", "Edit"), write: true } })).sub).toBe("05 Spec review wants to change files in a linked folder")
  expect(st(run({ status: "waiting", ask: ask("budget") })).sub).toBe("05 Spec review has used the run's budget")
  expect(st(run({ status: "running", ended_at: null, running: [{ no: "03", name: "Draft" }] })))
    .toEqual({ cls: "blue", words: "Running", sub: "03 Draft · 2:05 so far", createPipeline: false })
  expect(st(run({ status: "running", ended_at: null })).sub).toBe("2:05 so far")
  expect(st(run({ status: "paused" }))).toEqual({ cls: "", words: "Paused", sub: "Run 7 is paused", createPipeline: false })
  expect(st(run({ status: "queued" }))).toEqual({ cls: "", words: "Queued", sub: "Waits for the folder to be free", createPipeline: false })
  expect(st(run({ status: "done" }))).toEqual({ cls: "ok", words: "Finished 2 h ago", sub: "$0.94", createPipeline: false })
  expect(st(run({ status: "stopped" }))).toEqual({ cls: "", words: "Stopped 2 h ago", sub: "$0.94", createPipeline: false })
  expect(st(run({ status: "failed", resume_from: { id: "r", no: "08", name: "Run tests" } }))).toEqual({ cls: "", words: "Failed", sub: "Stopped at 08 Run tests", createPipeline: false })
  expect(st(run({ status: "failed" })).sub).toBe("Open History to see why")
  expect(st(null, [])).toEqual({ cls: "", words: "Ready", sub: "Add a pipeline to start a run", createPipeline: true })
  expect(st(null)).toEqual({ cls: "", words: "Ready", sub: "Start a run from Pipelines", createPipeline: false })
})
