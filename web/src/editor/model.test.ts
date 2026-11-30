import { parse } from "yaml"
import { toYaml } from "./yaml"
import { expect, test } from "vitest"
import fixtureJson from "../../../tests/fixtures/jira-to-mr.json"
import { continuesFrom, setKind, fieldIds, newField, blankModel, fromPipeline, insertAfter, stages, stepIds, toPipelineJson, toStations, updateNode } from "./model"

const fixture = () => fromPipeline(fixtureJson as never)

test("stations for the line map", () => {
  const st = toStations(fixture())
  expect(st).toHaveLength(11)
  expect(st.every((s) => s.state === "wait")).toBe(true)
  const by = (id: string) => st.find((s) => s.id === id)!
  expect(by("sign-off").backTo).toBe("implement")
  expect(by("implement").parallelGroup).not.toBeNull()
  expect(by("implement").parallelGroup).toBe(by("write-tests").parallelGroup)
  expect(by("fetch-ticket").parallelGroup).toBeNull()
  expect(by("code-review").sub).toBe("Codex")
  expect(by("fetch-ticket").sub).toBe("Claude Code")
  expect([by("doc-review").sub, by("run-tests").sub, by("open-mr").sub]).toEqual(["Gate", "Check", "Action"])
})

test("pipeline JSON round-trips", () => {
  expect(toPipelineJson(fixture())).toEqual(fixtureJson)
})

test("stages pair a parallel node with the one before, never a gate", () => {
  expect(stages(fixture()).map((g) => g.length)).toEqual([1, 1, 1, 1, 1, 2, 1, 1, 1, 1])
  let m = insertAfter(blankModel(), "n1", "gate").model
  m = insertAfter(m, "n2", "agent").model
  m = updateNode(m, "n3", { par: true })
  expect(stages(m).map((g) => g.length)).toEqual([1, 1, 1])
})

test("insertAfter places nodes and defaults", () => {
  const a = insertAfter(blankModel(), "n1", "check")
  expect(a.model.nodes.map((n) => n.name)).toEqual(["New agent step", "New check"])
  expect(a.model.nodes[1].run).toBe("npm test")
  const g = insertAfter(a.model, null, "gate")
  expect(g.model.nodes[2].back).toBe("n2")
  expect(g.key).toBe(g.model.nodes[2].key)
  expect(Object.values(stepIds(g.model))).toEqual(["new-agent-step", "new-check", "new-gate"])
})

test("insertAfter the first of a pair inserts after its partner", () => {
  const f = fixture()
  const impl = f.nodes.find((n) => n.name === "Implement")!
  for (const kind of ["agent", "gate"] as const) {
    const r = insertAfter(f, impl.key, kind)
    const names = r.model.nodes.map((n) => n.name)
    expect(names.slice(names.indexOf("Implement"), names.indexOf("Implement") + 3)).toEqual(["Implement", "Write tests", r.model.nodes.find((n) => n.key === r.key)!.name])
    expect(stages(r.model).map((g) => g.length)).toEqual([1, 1, 1, 1, 1, 2, 1, 1, 1, 1, 1])
    if (kind === "gate") expect(r.model.nodes.find((n) => n.key === r.key)!.back).toBe(f.nodes.find((n) => n.name === "Write tests")!.key)
  }
})

test("loaded ids are kept: renaming never changes them", () => {
  const f = fixture()
  const impl = f.nodes.find((n) => n.name === "Implement")!
  const m = updateNode(f, impl.key, { name: "Build it" })
  expect(stepIds(m)[impl.key]).toBe("implement")
  expect(toPipelineJson(m).steps).toContainEqual(expect.objectContaining({ parallel: expect.arrayContaining([expect.objectContaining({ id: "implement", name: "Build it" })]) }))
})

test("a loaded id that is not its name's slug is kept", () => {
  const j = structuredClone(fixtureJson) as any
  j.steps[0].id = "step_1.x"
  const m = fromPipeline(j)
  expect(stepIds(m)[m.nodes[0].key]).toBe("step_1.x")
  expect(m.nodes[0].id).toBe("step_1.x")
})

test("newField ids are unique across the pipeline", () => {
  const m = fromPipeline({ name: "p", default: false, agent: "claude-code", inputs: [newField(blankModel())], steps: [] })
  expect(newField(m).id).toBe("field-2")
  expect([...fieldIds(m)]).toEqual(["field"])
  expect(fieldIds(m, m.inputs).size).toBe(0)
})

test("a new station continues the earlier session of the same agent, and the YAML says so", () => {
  const a = insertAfter(blankModel(), "n1", "agent")
  expect(a.model.nodes[1].session).toBe("continue")
  expect(continuesFrom(a.model, a.key)?.key).toBe("n1")
  expect(toYaml(a.model, "f.yaml").text).toContain("session: continue")
  expect(blankModel().nodes[0].session).toBeNull() // nothing earlier to carry on
  const other = updateNode({ ...blankModel(), agent: "codex" }, "n1", { agent: "claude-code" })
  expect(insertAfter(other, "n1", "agent").model.nodes[1].session).toBeNull() // the earlier one is another agent
  const gate = setKind(a.model, a.key, "gate")
  expect(gate.nodes[1].session).toBeNull()
  expect(setKind(gate, a.key, "agent").nodes[1].session).toBe("continue")
})

test("side by side stations never write a session setting", () => {
  const a = insertAfter(blankModel(), "n1", "agent")
  expect(toYaml(updateNode(a.model, a.key, { par: true }), "f.yaml").text).not.toContain("session:")
})

test("context is written only when it differs from the default", () => {
  expect(toYaml(blankModel(), "f.yaml").text).not.toContain("context:")
  const m = updateNode({ ...blankModel(), context: "project" }, "n1", { context: "lean" })
  expect(parse(toYaml(m, "f.yaml").text)).toMatchObject({ context: "project", steps: [{ context: "lean" }] })
})

test("only a check station keeps a machine, and the YAML names it", () => {
  const a = insertAfter(blankModel(), "n1", "check")
  const m = updateNode(a.model, a.key, { machine: "linux-ci" })
  expect(parse(toYaml(m, "f.yaml").text).steps[1]).toMatchObject({ type: "check", machine: "linux-ci" })
  expect(toYaml(setKind(m, a.key, "agent"), "f.yaml").text).not.toContain("machine:")
})
