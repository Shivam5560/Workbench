import type { HomeJson } from "../api"
import { ago } from "../history/when"
import { fmtT, usd } from "../run/reducer"

export type HomeLine = HomeJson["lines"][number]
export type HomeStatus = { cls: "red" | "blue" | "ok" | ""; words: string; sub: string; createPipeline: boolean }

const at = (no: string | null, name: string | null) => [no, name].filter(Boolean).join(" ")

// The right-hand cell of a home row. `now` is epoch seconds.
export function homeStatus(line: HomeLine, now: number): HomeStatus {
  const r = line.run
  const s = (cls: HomeStatus["cls"], words: string, sub: string): HomeStatus => ({ cls, words, sub, createPipeline: false })
  if (!r) {
    const none = line.pipelines.length === 0
    return { cls: "", words: "Ready", sub: none ? "Add a pipeline to start a run" : "Start a run from Pipelines", createPipeline: none }
  }
  if (r.ask) {
    const who = at(r.ask.no, r.ask.name) || "A station"
    const what = { gate: "is ready for your sign-off", check_failed: "failed", question: "is asking you a question", input: "is waiting for your input", budget: "has used the run's budget", folder: r.ask.write ? "wants to change files in a linked folder" : "wants to read a linked folder",
      permission: !r.ask.tool || r.ask.tool === "Bash" ? "is asking to run a command" : `is asking to use ${r.ask.tool}` }[r.ask.kind]
    return s("red", "Your turn", `${who} ${what}`)
  }
  switch (r.status) {
    case "paused": return s("", "Paused", `Run ${r.id} is paused`)
    case "queued": return s("", "Queued", "Waits for the folder to be free")
    case "done": return s("ok", `Finished ${ago(r.ended_at ?? r.started_at, now)}`, usd(r.cost_usd))
    case "stopped": return s("", `Stopped ${ago(r.ended_at ?? r.started_at, now)}`, usd(r.cost_usd))
    case "failed": return s("", "Failed", r.resume_from ? `Stopped at ${at(r.resume_from.no, r.resume_from.name)}` : "Open History to see why")
    default: {
      const t = `${fmtT(now - r.started_at)} so far`, first = r.running[0]
      return s("blue", "Running", first ? `${at(first.no, first.name)} · ${t}` : t)
    }
  }
}
