import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react"
import fixtureJson from "../../../tests/fixtures/jira-to-mr.json"
import runInputsJson from "../../../tests/fixtures/run-inputs.json"
import { LineMap } from "../lineMap/LineMap"
import { Inspector, type AgentInfo } from "./Inspector"
import { blankModel, fromPipeline, stepIds, toStations } from "./model"

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const model = () => fromPipeline(fixtureJson as never)
const agents: AgentInfo[] = [
  { name: "claude-code", label: "Claude Code", available: true, reason: "" },
  { name: "codex", label: "Codex", available: false, reason: "not set up yet" },
  { name: "github-copilot", label: "GitHub Copilot", available: true, reason: "" },
]
const keyOf = (m: ReturnType<typeof model>, id: string) => m.nodes.find((n) => stepIds(m)[n.key] === id)!.key
const show = (id: string, onChange = vi.fn(), onSelect = vi.fn()) => {
  const m = model()
  render(<Inspector model={m} selectedKey={keyOf(m, id)} agents={agents} onChange={onChange} onSelect={onSelect} />)
  return m
}

const catalogue = (models: unknown[], error = "") =>
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ models, error }))))
const info = (id: string, efforts: string[], isDefault = false) => ({ id, name: id.toUpperCase(), description: "", efforts, default: isDefault })
const labels = (name: string) => within(screen.getByLabelText(name)).getAllByRole("option").map((o) => o.textContent)
const agentModel = (agent: string) => fromPipeline({ ...(fixtureJson as never as { steps: unknown[] }), agent } as never)

test("gate shows only earlier stations as send-back targets", () => {
  show("sign-off")
  const opts = within(screen.getByLabelText("If you send it back, go to")).getAllByRole("option").map((o) => o.textContent)
  expect(opts[0]).toBe("Nowhere (this gate can only approve)")
  expect(opts[1]).toBe("01 Fetch ticket")
  expect(opts[opts.length - 1]).toMatch(/^09 /)
  expect(opts.some((t) => t!.startsWith("11"))).toBe(false)
  expect(opts).toHaveLength(10)
})

test("agent select marks agents that are not set up", () => {
  show("fetch-ticket")
  const opts = within(screen.getByLabelText("Agent")).getAllByRole("option").map((o) => o.textContent)
  expect(opts).toEqual(["Project default (Claude Code)", "Claude Code", "Codex (not installed)", "GitHub Copilot"])
})

test("agent select always lists the three agents, even when /api/agents gave nothing", () => {
  const m = model()
  render(<Inspector model={m} selectedKey={keyOf(m, "fetch-ticket")} agents={[]} onChange={() => {}} onSelect={() => {}} />)
  const opts = within(screen.getByLabelText("Agent")).getAllByRole("option").map((o) => o.textContent)
  expect(opts).toEqual(["Project default (Claude Code)", "Claude Code", "Codex", "GitHub Copilot"])
})

test("type buttons are a group labelled Type", () => {
  show("fetch-ticket")
  expect(within(screen.getByRole("group", { name: "Type" })).getAllByRole("button")).toHaveLength(5)
})

test("parallel option hidden for first station and gates", () => {
  const q = () => screen.queryByLabelText(/Run at the same time/)
  show("fetch-ticket")
  expect(q()).toBeNull()
  cleanup()
  show("sign-off")
  expect(q()).toBeNull()
  cleanup()
  show("write-tests") // second of a pair: stays visible so it can be unchecked
  expect((q() as HTMLInputElement).checked).toBe(true)
})

test("typing in Instructions calls onChange with the new prompt", () => {
  const onChange = vi.fn()
  const m = show("fetch-ticket", onChange)
  fireEvent.change(screen.getByLabelText("Instructions"), { target: { value: "Do it" } })
  const next = onChange.mock.calls[0][0]
  expect(next.nodes.find((n: { key: string }) => n.key === keyOf(m, "fetch-ticket")).prompt).toBe("Do it")
})

test("remove is disabled for the only station, and a check shows its command", () => {
  const m = { ...model(), nodes: [model().nodes[0]] }
  render(<Inspector model={m} selectedKey={m.nodes[0].key} agents={agents} onChange={() => {}} onSelect={() => {}} />)
  expect((screen.getByRole("button", { name: "Remove station" }) as HTMLButtonElement).disabled).toBe(true)
})

test("edit mode draws a plus between each stage and no plus in run mode", () => {
  const stations = toStations(model())
  const { unmount } = render(<LineMap stations={stations} lineColor="sky" />)
  expect(screen.queryAllByRole("button", { name: /^Insert a station/ })).toHaveLength(0)
  unmount()
  const onInsert = vi.fn()
  const { container } = render(<LineMap stations={stations} lineColor="sky" edit={{ onInsert }} />)
  const plus = screen.getAllByRole("button", { name: /^Insert a station after / })
  expect(plus).toHaveLength(9)
  fireEvent.click(plus[2])
  expect(onInsert).toHaveBeenCalledWith(2)
  expect(container.querySelectorAll(".stn.edit")).toHaveLength(11)
})

test("May use linked folders fills the step's linked list; absent without linked folders", () => {
  const onChange = vi.fn()
  const m = blankModel()
  const ag = [{ name: "codex", label: "Codex", available: false, reason: "" }]
  const { unmount } = render(<Inspector model={m} selectedKey="n1" agents={ag} linked={["broker-frontend"]} onChange={onChange} onSelect={() => {}} />)
  expect(within(screen.getByLabelText("Agent")).getByText("Codex (not installed)")).toBeTruthy()
  fireEvent.click(screen.getByLabelText(/May use linked folders/))
  expect(onChange.mock.calls[0][0].nodes[0].linkedFolders).toEqual(["broker-frontend"])
  unmount()
  render(<Inspector model={m} selectedKey="n1" agents={ag} linked={[]} onChange={onChange} onSelect={() => {}} />)
  expect(screen.queryByLabelText(/May use linked folders/)).toBeNull()
})

test("inspector edits an input step's fields; options textarea keeps descriptions of unchanged labels", () => {
  const m = fromPipeline(runInputsJson as never)
  const onChange = vi.fn()
  render(<Inspector model={m} selectedKey="n2" agents={agents} onChange={onChange} onSelect={() => {}} />)
  expect(screen.queryByLabelText("Instructions")).toBeNull()
  fireEvent.change(screen.getByLabelText("Label"), { target: { value: "Depth" } })
  expect(onChange.mock.calls[0][0].nodes[1].fields[0].label).toBe("Depth")
  fireEvent.change(screen.getByLabelText(/^Options/), { target: { value: "Medium\nLow\nHigher" } })
  expect(onChange.mock.calls[1][0].nodes[1].fields[0].options).toEqual([
    { label: "Medium", description: null }, { label: "Low", description: "Fast, fewer findings" }, { label: "Higher", description: null }])
  expect(screen.queryByText("This id is used by another field.")).toBeNull()
})

test("a field id used elsewhere is flagged", () => {
  const m = fromPipeline(runInputsJson as never)
  m.inputs[0].id = "depth"
  render(<Inspector model={m} selectedKey="n2" agents={agents} onChange={() => {}} onSelect={() => {}} />)
  expect(screen.getByText("This id is used by another field.")).toBeTruthy()
})


test("Claude Code picks its model and effort from your own list", async () => {
  catalogue([info("", ["low", "high"], true), info("opus", ["low", "high"]), info("haiku", [])])
  const onChange = vi.fn()
  const m = show("fetch-ticket", onChange)
  await screen.findByRole("option", { name: "OPUS" })
  const sel = screen.getByLabelText("Model") as HTMLSelectElement
  expect(Array.from(sel.options).map((o) => o.value)).toEqual(["", "opus", "haiku"])
  expect(labels("Effort")).toEqual(["Default (the agent's own setting)", "Low", "High"])
  fireEvent.change(sel, { target: { value: "opus" } })
  expect(onChange.mock.calls[0][0].nodes.find((n: { key: string }) => n.key === keyOf(m, "fetch-ticket")).model).toBe("opus")
  fireEvent.change(screen.getByLabelText("Effort"), { target: { value: "high" } })
  expect(onChange.mock.calls[1][0].nodes.find((n: { key: string }) => n.key === keyOf(m, "fetch-ticket")).effort).toBe("high")
})

test("a model name set in YAML stays selectable", () => {
  const m = fromPipeline(fixtureJson as never)
  m.nodes[0].model = "claude-sonnet-5-5"
  render(<Inspector model={m} selectedKey={m.nodes[0].key} agents={agents} onChange={vi.fn()} onSelect={vi.fn()} />)
  expect((screen.getByLabelText("Model") as HTMLSelectElement).value).toBe("claude-sonnet-5-5")
})

test("model and effort offer what the agent says you have, and follow the chosen model", async () => {
  catalogue([info("big", ["low", "max", "ultra"], true), info("small", ["low"])])
  const m = agentModel("codex"), onChange = vi.fn()
  m.nodes[0].effort = "ultra"
  render(<Inspector model={m} selectedKey={m.nodes[0].key} agents={agents} onChange={onChange} onSelect={vi.fn()} />)
  await screen.findByRole("option", { name: "SMALL" })
  expect(labels("Model")).toEqual(["Default (Codex's own setting)", "BIG", "SMALL"])
  expect(labels("Effort")).toEqual(["Default (the agent's own setting)", "Low", "Max", "Ultra"])
  fireEvent.change(screen.getByLabelText("Model"), { target: { value: "small" } })
  expect(onChange.mock.calls[0][0].nodes[0]).toMatchObject({ model: "small", effort: null }) // small has no Ultra
})

test("effort is off for a model without one, and a saved value outside the list stays visible", async () => {
  catalogue([info("auto", [])])
  const m = agentModel("github-copilot")
  render(<Inspector model={m} selectedKey={m.nodes[0].key} agents={agents} onChange={vi.fn()} onSelect={vi.fn()} />)
  await screen.findByRole("option", { name: "AUTO" })
  expect((screen.getByLabelText("Effort") as HTMLSelectElement).disabled).toBe(true)
  cleanup()
  m.nodes[0].model = "gone"
  m.nodes[0].effort = "high"
  render(<Inspector model={m} selectedKey={m.nodes[0].key} agents={agents} onChange={vi.fn()} onSelect={vi.fn()} />)
  expect(await screen.findByRole("option", { name: "gone (not in your list)" })).toBeTruthy()
  expect((screen.getByLabelText("Effort") as HTMLSelectElement).value).toBe("high")
})

test("when the agent can't be asked you can still type a model", async () => {
  catalogue([], "codex was not found on PATH")
  const m = agentModel("codex")
  render(<Inspector model={m} selectedKey={m.nodes[0].key} agents={agents} onChange={vi.fn()} onSelect={vi.fn()} />)
  await screen.findByText(/codex was not found on PATH/)
  expect(screen.getByLabelText("Model").tagName).toBe("INPUT")
})

const fixModel = () => fromPipeline({ name: "P", default: false, agent: "claude-code", steps: [
  { id: "a", name: "A", type: "agent", agent: null, prompt: "p", run: null, on_send_back: null, linked_folders: [] },
  { id: "g", name: "G", type: "gate", agent: null, prompt: null, run: null, on_send_back: null, linked_folders: [] },
  { id: "f", name: "F", type: "agent", agent: null, prompt: null, prompt_file: "r.md", run: null, on_send_back: null, linked_folders: [] },
  { id: "c", name: "C", type: "check", agent: null, prompt: null, run: "x", on_send_back: null, linked_folders: [] },
] } as never)

test("on fail lists only earlier agent and action stations, and tries show once one is picked", () => {
  const m = fixModel(), onChange = vi.fn()
  const { rerender } = render(<Inspector model={m} selectedKey={keyOf(m, "c")} agents={agents} onChange={onChange} onSelect={vi.fn()} />)
  expect(labels("On fail, send to")).toEqual(["Nowhere (stop and ask me)", "01 A", "03 F"])
  expect(screen.queryByLabelText("Tries")).toBeNull()
  fireEvent.change(screen.getByLabelText("On fail, send to"), { target: { value: keyOf(m, "a") } })
  const next = onChange.mock.calls[0][0]
  expect(next.nodes[3].back).toBe(keyOf(m, "a"))
  rerender(<Inspector model={next} selectedKey={keyOf(m, "c")} agents={agents} onChange={onChange} onSelect={vi.fn()} />)
  expect((screen.getByLabelText("Tries") as HTMLInputElement).value).toBe("3")
})

test("prompt file shows read-only", async () => {
  const m = fixModel()
  render(<Inspector model={m} selectedKey={keyOf(m, "f")} agents={agents} onChange={vi.fn()} onSelect={vi.fn()}
    readPromptFile={async (p) => `text of ${p}`} />)
  const box = await screen.findByDisplayValue("text of r.md")
  expect((box as HTMLTextAreaElement).readOnly).toBe(true)
  expect(screen.getByLabelText("Instructions from r.md")).toBe(box)
  screen.getByText("Edit this file to change the instructions.")
})
