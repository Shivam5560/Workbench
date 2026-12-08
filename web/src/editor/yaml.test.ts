import { expect, test } from "vitest"
import { parse } from "yaml"
import runInputsYaml from "../../../tests/fixtures/run-inputs.editor.yaml?raw"
import runInputsJson from "../../../tests/fixtures/run-inputs.json"
import golden from "../../../tests/fixtures/jira-to-mr.editor.yaml?raw"
import fixtureJson from "../../../tests/fixtures/jira-to-mr.json"
import { blankModel, fromPipeline, insertAfter, removeNode, setKind, updateNode } from "./model"
import { toYaml } from "./yaml"

const fixture = () => fromPipeline(fixtureJson as never)

test("generates the golden YAML for the fixture pipeline", () => {
  expect(toYaml(fixture(), ".claude/pipelines/jira-to-mr.yaml").text).toBe(golden)
})

test("round-trips YAML-special strings", () => {
  for (const s of ["a: b", "x #y", "\"q\"", "'q'", "- lead", "*star", "&a", "!t", "@x", "yes", "No", "true", "null", "12", "1e3", "trail ", "two\nlines", "tab\there", "ünïcode", "a\u2028b", "0x1F", "2020-01-01"]) {
    const m = updateNode(blankModel(), "n1", { prompt: s, name: s })
    const step = parse(toYaml(m, "f.yaml").text).steps[0]
    expect(step.prompt).toBe(s)
    expect(step.name).toBe(s)
  }
})

test("linked folders with commas stay one item", () => {
  const m = updateNode(blankModel(), "n1", { prompt: "p", linkedFolders: ["a, b", "c"] })
  expect(parse(toYaml(m, "f.yaml").text).steps[0].linked_folders).toEqual(["a, b", "c"])
})

test("empty required text is written as an empty string", () => {
  const y = parse(toYaml(blankModel(), "f.yaml").text)
  expect(y.steps[0].prompt).toBe("")
})

test("dedupes and repairs ids", () => {
  let m = blankModel()
  for (const name of ["Review", "Review", "???"]) m = insertAfter(m, null, "agent").model
  m = { ...m, nodes: m.nodes.slice(1).map((n, i) => ({ ...n, name: ["Review", "Review", "???"][i] })) }
  m = insertAfter(m, null, "gate").model
  const steps = parse(toYaml(m, "f.yaml").text).steps
  expect(steps.map((s: { id: string }) => s.id)).toEqual(["review", "review-2", "step", "new-gate"])
  expect(steps[3].on_send_back).toBe("step")
  m = updateNode(m, m.nodes[3].key, { back: m.nodes[1].key })
  expect(parse(toYaml(m, "f.yaml").text).steps[3].on_send_back).toBe("review-2")
  // a kept (loaded) id is reserved first: a new node whose slug collides with it moves on
  m = { ...m, nodes: [{ ...m.nodes[0], id: "review-2" }, ...m.nodes.slice(1)] }
  expect(parse(toYaml(m, "f.yaml").text).steps.map((s: { id: string }) => s.id)).toEqual(["review-2", "review", "step", "new-gate"])
})

test("escapes DEL, C1 controls and U+FFFE/FFFF so PyYAML accepts the file", () => {
  for (const s of ["ab", "ab", "ab", "ab", "a￾b", "a￿b"]) {
    const t = toYaml(updateNode(blankModel(), "n1", { prompt: s, name: s }), "f.yaml").text
    expect(t).not.toMatch(/[-￾￿]/)
    const step = parse(t).steps[0]
    expect([step.prompt, step.name]).toEqual([s, s])
  }
})

test("the header comment is the file's real path", () => {
  expect(toYaml(blankModel(), ".codex/pipelines/x.yaml").lines[0].text).toBe("# .codex/pipelines/x.yaml")
})

test("edits keep the model valid", () => {
  let m = fixture()
  const key = (name: string) => m.nodes.find((n) => n.name === name)!.key
  // remove a back target: the gate loses its target and YAML has no on_send_back for it
  m = removeNode(m, key("Fetch ticket")).model
  expect(m.nodes.find((n) => n.name === "Doc review")!.back).toBeNull()
  expect(toYaml(m, "f.yaml").text).not.toContain("on_send_back: fetch-ticket")
  // a parallel node turned into a gate stops being parallel
  m = setKind(m, key("Write tests"), "gate")
  const g = m.nodes.find((n) => n.name === "Write tests")!
  expect(g.par).toBe(false)
  expect(g.back).toBe(key("Implement"))
  // leaving gate clears back
  expect(setKind(m, g.key, "action").nodes.find((n) => n.key === g.key)!.back).toBeNull()
  // removing the first of a pair frees its partner
  const f = fixture()
  const impl = f.nodes.find((n) => n.name === "Implement")!
  const r = removeNode(f, impl.key)
  expect(r.model.nodes.find((n) => n.name === "Write tests")!.par).toBe(false)
  expect(r.select).toBe(f.nodes.find((n) => n.name === "Write tests")!.key)
})

test("parallel pair emits a parallel block and tags lines", () => {
  const { lines } = toYaml(fixture(), "f.yaml")
  const impl = fixture().nodes.find((n) => n.name === "Implement")!.key
  const tests = fixture().nodes.find((n) => n.name === "Write tests")!.key
  expect(lines.find((l) => l.text === "  - parallel:")!.key).toBe(impl)
  expect(lines.some((l) => l.key === tests && l.text === "      - id: write-tests")).toBe(true)
  expect(lines[0].key).toBeNull()
})

test("generates the golden YAML for inputs and input steps", () => {
  expect(toYaml(fromPipeline(runInputsJson as never), ".claude/pipelines/run-inputs.yaml").text).toBe(runInputsYaml)
})

test("setKind to input unpairs, clears send-back and adds a field", () => {
  let m = insertAfter(blankModel(), "n1", "gate").model
  m = setKind(m, "n2", "input")
  const n = m.nodes[1]
  expect([n.par, n.back, n.fields.map((f) => f.id)]).toEqual([false, null, ["field"]])
  expect(toYaml(m, "f.yaml").text).toContain("    type: input\n    fields:\n      - id: field\n        label: New field\n        kind: text\n")
})


test("model is written right after agent, only for agent and action steps", () => {
  const m = updateNode(blankModel(), "n1", { prompt: "p", agent: "codex", model: "gpt-5.1-codex" })
  const text = toYaml(m, "f.yaml").text
  expect(text).toContain(["    agent: codex", "    model: gpt-5.1-codex", "    prompt:"].join(String.fromCharCode(10)))
  expect(parse(text).steps[0].model).toBe("gpt-5.1-codex")
  expect(toYaml(updateNode(m, "n1", { model: null }), "f.yaml").text).not.toContain("model:")
  expect(toYaml(updateNode(m, "n1", { kind: "check", run: "x" }), "f.yaml").text).not.toContain("model:")
})

test("keeps prompt_file, on_fail and max_attempts on save", () => {
  const m = fromPipeline({ name: "P", default: false, agent: "claude-code", steps: [
    { id: "a", name: "A", type: "agent", agent: null, prompt: null, prompt_file: "prompts/a.md", run: null, on_send_back: null, linked_folders: [] },
    { id: "c", name: "C", type: "check", agent: null, prompt: null, run: "x", on_fail: "a", max_attempts: 5, on_send_back: null, linked_folders: [] },
    { id: "d", name: "D", type: "check", agent: null, prompt: null, run: "y", on_fail: "a", max_attempts: 3, on_send_back: null, linked_folders: [] },
  ] } as never)
  const [a, c, d] = parse(toYaml(m, "f.yaml").text).steps
  expect(a.prompt_file).toBe("prompts/a.md")
  expect("prompt" in a).toBe(false)
  expect([c.on_fail, c.max_attempts]).toEqual(["a", 5])
  expect([d.on_fail, "max_attempts" in d]).toEqual(["a", false]) // 3 is the default
})

test("assign is written and read back; empty means you", () => {
  const m = updateNode(blankModel(), "n1", { prompt: "p", assign: "ana@x.io" })
  const step = parse(toYaml(m, "f.yaml").text).steps[0]
  expect(step.assign).toBe("ana@x.io")
  expect(fromPipeline({ name: "x", default: false, agent: "claude-code", steps: [step] }).nodes[0].assign).toBe("ana@x.io")
  expect(parse(toYaml(blankModel(), "f.yaml").text).steps[0].assign).toBeUndefined()
})
