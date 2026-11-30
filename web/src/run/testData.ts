import type { RunStatus, ServerEvent, Snapshot, SnapStep } from "./reducer"

export const step = (id: string, no: string, name: string, type: SnapStep["type"], status = "wait",
  extra: Partial<SnapStep> = {}): SnapStep => ({
  id, no, name, type, agent: type === "agent" || type === "action" ? "claude-code" : null, status, secs: 0, cost: 0,
  parallel_group: null, on_send_back: null, prompt: null, ...extra,
})

export function snapshot(steps: SnapStep[] = [
  step("implement", "06", "Implement", "agent", "wait", { parallel_group: 5 }),
  step("write-tests", "07", "Write tests", "agent", "wait", { parallel_group: 5 }),
  step("sign-off", "10", "Sign-off", "gate", "wait", { on_send_back: "implement" }),
  step("open-mr", "11", "Open MR", "action"),
], status: RunStatus = "running"): Snapshot {
  return {
    run: {
      id: 27, project_path: "C:/code/broker-buddy", pipeline_file: ".claude/pipelines/jira-to-mr.yaml",
      title: "Fee cap before FX conversion", slot_key: "dir:C:/code/broker-buddy", status, started_at: 0,
      ended_at: null, cost_usd: 0.91, tokens: 1000, budget_usd: 5, branch: null,
    },
    steps, pending: [], queue_position: 0,
  }
}

export const ev = (seq: number, kind: string, step_id: string | null, data: Record<string, unknown>,
  actor: ServerEvent["actor"] = "workbench"): ServerEvent => ({ seq, ts: seq, actor, kind, step_id, data })
