// Hand-emits the editor YAML in the fixed layout of tests/fixtures/jira-to-mr.editor.yaml.
import type { FieldJson } from "../fields/Fields"
import { stages, stepIds, type AgentName, type EdModel, type EdNode } from "./model"

export const AGENT_DIRS: Record<AgentName, string> = { "claude-code": ".claude", codex: ".codex", "github-copilot": ".github" }
const RESERVED = /^(y|n|yes|no|true|false|on|off|null|~)$/i
const NUMERIC = /^(0[xob]|\d[\d._,-]*([eE][-+]?\d+)?$)/i
// JSON leaves these literal: U+0085/2028/2029 read as line breaks, and PyYAML rejects DEL, C1 controls and U+FFFE/FFFF.
// The plain pattern below is ASCII-only, so any of them forces quoting.
const UNSAFE = new RegExp("[\u007f-\u009f\u2028\u2029\ufffe\uffff]", "g")

// Plain only when it can't be misread; otherwise a JSON string, which is a valid YAML double-quoted scalar.
function scalar(s: string, flow = false): string {
  const plain = /^[A-Za-z0-9/][A-Za-z0-9 ._/()',-]*$/.test(s) && !s.endsWith(" ") && !RESERVED.test(s) && !NUMERIC.test(s) && !(flow && s.includes(","))
  return plain ? s : JSON.stringify(s).replace(UNSAFE, (c) => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"))
}

export function toYaml(m: EdModel, file: string): { text: string; lines: { text: string; key: string | null }[] } {
  const lines: { text: string; key: string | null }[] = []
  const add = (text: string, key: string | null = null) => lines.push({ text, key })
  const ids = stepIds(m)
  add(`# ${file}`) // the project-relative path the file is (or will be) saved at
  add(`name: ${scalar(m.name)}`)
  add(`default: ${m.isDefault}`)
  add(`agent: ${m.agent}   # project default; steps may override`)
  if (m.context && m.context !== "full") add(`context: ${m.context}`)
  const value = (v: unknown): string =>
    typeof v === "string" ? scalar(v) : Array.isArray(v) ? `[${v.map((x) => scalar(String(x), true)).join(", ")}]` : JSON.stringify(v)
  const fieldYaml = (f: FieldJson, d: number, key: string | null) => {
    const p = " ".repeat(d), q = p + "  "
    add(`${p}- id: ${scalar(f.id)}`, key)
    add(`${q}label: ${scalar(f.label)}`, key)
    add(`${q}kind: ${f.kind}`, key)
    if (f.required) add(`${q}required: true`, key)
    if (f.help) add(`${q}help: ${scalar(f.help)}`, key)
    if (f.default !== null && f.default !== undefined) add(`${q}default: ${value(f.default)}`, key)
    if (f.options.length) {
      add(`${q}options:`, key)
      for (const o of f.options) {
        if (o.description) { add(`${q}  - label: ${scalar(o.label)}`, key); add(`${q}    description: ${scalar(o.description)}`, key) }
        else add(`${q}  - ${scalar(o.label)}`, key)
      }
    }
  }
  if (m.inputs.length) { add("inputs:"); m.inputs.forEach((f) => fieldYaml(f, 2, null)) }
  add("steps:")
  const step = (n: EdNode, ind: number, parallel = false) => {
    const p = " ".repeat(ind), k = n.key
    add(`${p}- id: ${scalar(ids[k])}`, k)
    add(`${p}  name: ${scalar(n.name)}`, k)
    add(`${p}  type: ${n.kind}`, k)
    if (n.stage) add(`${p}  stage: ${scalar(n.stage)}`, k)
    if (n.assign) add(`${p}  assign: ${scalar(n.assign)}`, k)
    if ((n.kind === "agent" || n.kind === "action") && n.when) add(`${p}  when: ${scalar(n.when)}`, k)
    if ((n.kind === "agent" || n.kind === "action") && n.whenAsk) add(`${p}  when_ask: ${scalar(n.whenAsk)}`, k)
    if (n.kind === "agent" && n.agent) add(`${p}  agent: ${scalar(n.agent)}`, k)
    if ((n.kind === "agent" || n.kind === "action") && n.model) add(`${p}  model: ${scalar(n.model)}`, k)
    if ((n.kind === "agent" || n.kind === "action") && n.effort) add(`${p}  effort: ${n.effort}`, k)
    if ((n.kind === "agent" || n.kind === "action") && n.context) add(`${p}  context: ${n.context}`, k)
    // side by side stations can't share a session
    if ((n.kind === "agent" || n.kind === "action") && n.session && !(parallel && n.session === "continue")) add(`${p}  session: ${n.session}`, k)
    if ((n.kind === "agent" || n.kind === "action") && n.promptFile) add(`${p}  prompt_file: ${scalar(n.promptFile)}`, k)
    else if (n.kind === "agent" || n.kind === "action") add(`${p}  prompt: ${scalar(n.prompt)}`, k)
    if (n.kind === "check") add(`${p}  run: ${scalar(n.run)}`, k)
    if (n.kind === "check" && n.machine) add(`${p}  machine: ${scalar(n.machine)}`, k)
    if (n.kind === "check" && n.back && ids[n.back]) {
      add(`${p}  on_fail: ${scalar(ids[n.back])}`, k)
      if (n.tries && n.tries !== 3) add(`${p}  max_attempts: ${n.tries}`, k)
    }
    if (n.kind === "gate") {
      add(`${p}  approver: run-owner`, k)
      if (n.back && ids[n.back]) add(`${p}  on_send_back: ${scalar(ids[n.back])}`, k)
    }
    if (n.kind === "input") { add(`${p}  fields:`, k); n.fields.forEach((f) => fieldYaml(f, ind + 4, k)) }
    if (n.linkedFolders.length) add(`${p}  linked_folders: [${n.linkedFolders.map((f) => scalar(f, true)).join(", ")}]`, k)
  }
  for (const g of stages(m)) {
    if (g.length === 2) { add("  - parallel:", g[0].key); g.forEach((n) => step(n, 6, true)) } else step(g[0], 2)
  }
  return { text: lines.map((l) => l.text).join("\n") + "\n", lines }
}
