import { expect, test } from "vitest"
import { applyEvent, fromSnapshot } from "./reducer"
import { ev, snapshot, step } from "./testData"

const initial = fromSnapshot(snapshot())

test("reducer dedupes replayed events and tracks pending asks", () => {
  let s = applyEvent(initial, ev(5, "ask", "write-tests", { ask_id: "a1", kind: "permission", payload: { tool: "Bash", input: { command: "mvn -q test" }, rule: "Bash(mvn *)" } }))
  s = applyEvent(s, ev(5, "ask", "write-tests", { ask_id: "a1", kind: "permission", payload: {} })) // replay
  expect(s.pending).toHaveLength(1)
  s = applyEvent(s, ev(6, "answer", "write-tests", { ask_id: "a1", decision: "allow_once" }, "you"))
  expect(s.pending).toHaveLength(0)
  expect(s.feed.at(-1)).toMatchObject({ kind: "me", to: "07 Write tests", text: "Allowed once: mvn -q test" })
})

test("totals are rebuilt from events, so a replay from the start does not double the snapshot", () => {
  expect(initial.run.cost_usd).toBe(0)
  let s = applyEvent(initial, ev(1, "usage", "implement", { usd: 0.25, tokens: 1200 }))
  s = applyEvent(s, ev(1, "usage", "implement", { usd: 0.25, tokens: 1200 }))
  s = applyEvent(s, ev(2, "usage", "write-tests", { usd: 0.5, tokens: 800 }))
  expect(s.run.cost_usd).toBeCloseTo(0.75)
  expect(s.run.tokens).toBe(2000)
  expect(s.steps.find(x => x.id === "implement")!.cost).toBeCloseTo(0.25)
  expect(s.lastSeq).toBe(2)
})

test("step status, feed rows and send back", () => {
  let s = applyEvent(initial, ev(1, "step_status", "implement", { status: "run" }))
  s = applyEvent(s, ev(2, "tool", "implement", { verb: "Edited", target: "pricing/QuoteService.java", meta: null, diff: [18, 4] }, "agent"))
  s = applyEvent(s, ev(3, "thinking", "implement", { text: "Cap first." }, "agent"))
  s = applyEvent(s, ev(4, "step_status", "write-tests", { status: "skipped" }))
  s = applyEvent(s, ev(5, "step_status", "implement", { status: "done" }))
  expect(s.steps.map(x => x.status)).toEqual(["done", "done", "wait", "wait"])
  expect(s.steps[1].skipped).toBe(true)
  expect(s.steps[0]).toMatchObject({ start: 1, end: 5 })
  expect(applyEvent(s, ev(9, "step_status", "implement", { status: "run" })).steps[0]).toMatchObject({ start: 9, end: null }) // sent back: the clock restarts
  expect(s.feed.map(f => f.kind)).toEqual(["tool", "think", "ms"])
  expect(s.feed[0]).toMatchObject({ verb: "Edited", target: "pricing/QuoteService.java", diff: [18, 4], step: "implement" })
  s = applyEvent(s, ev(6, "ask", "sign-off", { ask_id: "g1", kind: "gate", payload: {} }))
  s = applyEvent(s, ev(7, "answer", "sign-off", { ask_id: "g1", decision: "send_back", note: "Use the exchange calendar" }, "you"))
  expect(s.sentBack).toBe(1)
  expect(s.feed.at(-1)).toMatchObject({ kind: "me", to: "06 Implement", text: "Sent back: Use the exchange calendar" })
})

test("expired asks drop their card quietly; a raised budget comes from the ask, so replays agree", () => {
  let s = applyEvent(initial, ev(1, "ask", "write-tests", { ask_id: "a1", kind: "permission", payload: {} }))
  s = applyEvent(s, ev(2, "answer", "write-tests", { ask_id: "a1", decision: "expired", note: null }))
  expect(s.pending).toHaveLength(0)
  expect(s.feed).toHaveLength(0)
  s = applyEvent(s, ev(3, "ask", "implement", { ask_id: "b1", kind: "budget", payload: { spent_usd: 5.1, budget_usd: 5 } }))
  s = applyEvent(s, ev(4, "answer", "implement", { ask_id: "b1", decision: "raise", note: null }, "you"))
  expect(s.run.budget_usd).toBe(10)
  s = applyEvent(s, ev(5, "step_status", "implement", { status: "run" }))
  s = applyEvent(s, ev(6, "run_status", null, { status: "stopped" }))
  expect(s.run.status).toBe("stopped")
  expect(s.run.ended_at).toBe(6)
  expect(s.steps[0].status).toBe("wait") // a stopped run shows no station still working
})

test("send back lights the loop until the target finishes", () => {
  const gate = (s: ReturnType<typeof fromSnapshot>) => applyEvent(s, ev(1, "ask", "sign-off", { ask_id: "g1", kind: "gate", payload: {} }))
  let s = applyEvent(gate(initial), ev(2, "answer", "sign-off", { ask_id: "g1", decision: "send_back" }, "you"))
  expect(s.reworking).toEqual(["sign-off"])
  s = applyEvent(s, ev(3, "step_status", "implement", { status: "run" }))
  expect(s.reworking).toEqual(["sign-off"])
  expect(applyEvent(s, ev(4, "step_status", "implement", { status: "done" })).reworking).toEqual([])
  expect(applyEvent(s, ev(4, "run_status", null, { status: "stopped" })).reworking).toEqual([])
  // approving does not light anything
  expect(applyEvent(gate(initial), ev(2, "answer", "sign-off", { ask_id: "g1", decision: "approve" }, "you")).reworking).toEqual([])
})

test("answer texts for question and input", () => {
  const ask = (id: string, kind: string) => applyEvent(fromSnapshot(snapshot()), ev(1, "ask", "implement", { ask_id: id, kind, payload: {} }))
  const text = (kind: string, decision: string, values?: object) =>
    applyEvent(ask("x", kind), ev(2, "answer", "implement", { ask_id: "x", decision, note: null, values }, "you")).feed.at(-1)?.text
  expect(text("question", "answer", { Q1: "A, B", Q2: "Green" })).toBe("Answered: A, B; Green")
  expect(text("question", "skip")).toBe("Skipped the question")
  expect(text("input", "submit", { depth: "Low" })).toBe("Submitted")
})

test("a run that ends mid-step leaves no clock behind; empty thinking shows nothing", () => {
  let s = applyEvent(initial, ev(1, "step_status", "implement", { status: "run" }))
  s = applyEvent(s, ev(2, "thinking", "implement", { text: "" }, "agent"))
  expect(s.feed).toHaveLength(0)
  s = applyEvent(s, ev(3, "run_status", null, { status: "failed" }))
  expect(s.steps.find(x => x.id === "implement")).toMatchObject({ status: "wait", start: null, end: null })
})

test("a message sent while the step is asking is held, then delivered or reported", () => {
  let s = applyEvent(initial, ev(1, "message", "implement", { text: "use gradle", held: true }, "you"))
  expect(s.feed.at(-1)).toMatchObject({ kind: "me", held: true })
  s = applyEvent(s, ev(2, "delivered", "implement", { count: 1 }))
  expect(s.feed.at(-1)).toMatchObject({ kind: "me", held: false })
  s = applyEvent(s, ev(3, "message", "implement", { text: "and zero fees", held: true }, "you"))
  s = applyEvent(s, ev(4, "undelivered", "implement", { message: "Implement finished before your message reached it." }))
  expect(s.feed.filter(f => f.held)).toHaveLength(0)
  expect(s.feed.at(-1)).toMatchObject({ kind: "ms", ok: false, text: "Implement finished before your message reached it." })
})

test("step_status keeps carried_from", () => {
  let s = fromSnapshot(snapshot([step("a", "01", "A", "agent")]))
  s = applyEvent(s, ev(1, "step_status", "a", { status: "done", carried_from: 7 }))
  expect(s.steps[0].carried_from).toBe(7)
})

test("subagent events track running subagents and add feed lines", () => {
  let s = applyEvent(initial, ev(1, "step_status", "implement", { status: "run" }))
  s = applyEvent(s, ev(2, "subagent", "implement", { id: "t1", name: "A", status: "started" }, "agent"))
  s = applyEvent(s, ev(3, "subagent", "implement", { id: "t2", name: "B", status: "started" }, "agent"))
  s = applyEvent(s, ev(4, "subagent", "implement", { status: "waiting", count: 2 }, "agent"))
  s = applyEvent(s, ev(5, "subagent", "implement", { id: "t1", name: "A", status: "completed" }, "agent"))
  s = applyEvent(s, ev(6, "subagent", "implement", { id: "t3", name: "C", status: "started" }, "agent"))
  s = applyEvent(s, ev(7, "subagent", "implement", { id: "t3", name: "C", status: "failed" }, "agent"))
  expect(s.steps.find(x => x.id === "implement")!.subagents).toEqual({ t2: "B" })
  expect(s.feed.map(f => f.text)).toEqual(["Started subagent: A", "Started subagent: B", "Waiting for 2 subagents to finish.",
    "Subagent done: A", "Started subagent: C", "Subagent failed: C"])
  expect(s.feed.at(-1)!.ok).toBe(false)
})

test("a step that stops running clears its subagents", () => {
  let s = applyEvent(initial, ev(1, "step_status", "implement", { status: "run" }))
  s = applyEvent(s, ev(2, "subagent", "implement", { id: "t1", name: "A", status: "started" }, "agent"))
  expect(applyEvent(s, ev(3, "step_status", "implement", { status: "done" })).steps[0].subagents).toEqual({})
  expect(applyEvent(s, ev(3, "run_status", null, { status: "stopped" })).steps[0].subagents).toEqual({})
})

test("a subagent started by a follow-up on a done step is not listed as running", () => {
  let s = applyEvent(initial, ev(1, "step_status", "implement", { status: "done" }))
  s = applyEvent(s, ev(2, "subagent", "implement", { id: "t1", name: "A", status: "started" }, "agent"))
  expect(s.steps[0].subagents ?? {}).toEqual({})
})

test("live estimates count at once and the step's real usage replaces them", () => {
  const cost = (s: typeof initial) => [s.run.cost_usd, s.steps.find(x => x.id === "implement")!.cost]
  const [run0, step0] = cost(initial)
  let s = applyEvent(initial, ev(1, "live", "implement", { usd: 0.1, tokens: 500 }))
  s = applyEvent(s, ev(2, "live", "implement", { usd: 0.3, tokens: 900 }))
  expect(cost(s)[0]).toBeCloseTo(run0 + 0.3)
  expect(cost(s)[1]).toBeCloseTo(step0 + 0.3)
  s = applyEvent(s, ev(3, "usage", "implement", { usd: 0.25, tokens: 1200 }))
  expect(cost(s).map(v => +v.toFixed(6))).toEqual([+(run0 + 0.25).toFixed(6), +(step0 + 0.25).toFixed(6)])
  expect(s.steps.find(x => x.id === "implement")!.live).toBeUndefined()
})

test("a used-up plan limit shows in the feed", () => {
  const s = applyEvent(initial, ev(1, "limit", "implement", { message: "Claude Code's 5-hour limit is used up.", resets_at: 1 }))
  expect(s.feed.at(-1)).toMatchObject({ kind: "ms", ok: false, text: "Claude Code's 5-hour limit is used up." })
})

test("an iteration says which run it is another round of, and shows what testing found", () => {
  let s = fromSnapshot(snapshot([step("a", "01", "A", "agent")]))
  s = applyEvent(s, ev(1, "iterate", null, { from: 7, note: "Run 7 finished, then testing it found more to do:\nlogin 500s" }))
  expect(s.iterates).toBe(7)
  expect(s.feed.at(-1)).toMatchObject({ kind: "me", text: expect.stringContaining("login 500s") })
})

test("a re-run keeps what its earlier rounds spent", () => {
  const s = fromSnapshot({ ...snapshot([step("a", "01", "A", "agent")]), earlier: { runs: 2, usd: 1.5, tokens: 900 } })
  expect(s.earlier).toEqual({ runs: 2, usd: 1.5, tokens: 900 })
})

test("a hand-off names the teammate, follows their progress and comes back", () => {
  let s = fromSnapshot(snapshot([step("a", "01", "A", "agent"), step("b", "02", "B", "agent"), step("c", "03", "C", "agent")]))
  s = applyEvent(s, ev(1, "handoff", "b", { request_id: "r", to: "ana@x.io", to_name: "Ana", steps: ["b", "c"], branch: "feat" }))
  expect(s.steps.map(x => x.shared?.to_name ?? null)).toEqual([null, "Ana", "Ana"])
  expect(s.feed.at(-1)!.text).toBe("Handed B, C to Ana. The work is pushed to feat.")
  s = applyEvent(s, ev(2, "handoff_progress", "b", { request_id: "r", status: "accepted", progress: { done: 1, total: 2 } }))
  expect(s.steps[2].shared).toMatchObject({ state: "accepted", progress: { done: 1, total: 2 } })
  s = applyEvent(s, ev(3, "returned", "b", { request_id: "r", status: "done", to_name: "Ana", words: "finished their steps" }))
  expect(s.steps[1].shared!.state).toBe("done")
  expect(s.feed.at(-1)).toMatchObject({ text: "Ana finished their steps", ok: true })
})

test("a teammate's review answer counts as a send-back and names them", () => {
  let s = fromSnapshot(snapshot())
  const gate = s.steps.find(x => x.type === "gate")!
  s = applyEvent(s, ev(1, "ask", gate.id, { ask_id: "g1", kind: "gate", payload: {} }))
  s = applyEvent(s, ev(2, "review", gate.id, { request_id: "r", ask_id: "g1", to: "ana@x.io", to_name: "Ana" }))
  expect(s.steps.find(x => x.id === gate.id)!.shared).toMatchObject({ kind: "review", to_name: "Ana", state: "open" })
  s = applyEvent(s, { ...ev(3, "answer", gate.id, { ask_id: "g1", decision: "send_back", note: "add tests", by: "Ana" }), actor: "workbench" })
  expect(s.pending).toEqual([])
  expect(s.steps.find(x => x.id === gate.id)!.shared).toMatchObject({ state: "answered", by: "Ana" })
  expect(s.sentBack).toBe(gate.on_send_back ? 1 : 0)
  expect(s.feed.at(-1)!.text).toBe("Ana: Sent back: add tests")
})

test("each step keeps its stretches of work and of waiting for you, for the timeline", () => {
  let s = initial
  for (const [seq, status] of [[10, "run"], [15, "ask"], [20, "run"], [30, "failed"], [40, "run"], [45, "done"]] as const)
    s = applyEvent(s, ev(seq, "step_status", "implement", { status }))
  expect(s.steps.find(x => x.id === "implement")!.spans).toEqual([
    { a: 10, b: 15, k: "run" }, { a: 15, b: 20, k: "ask" }, { a: 20, b: 30, k: "run", end: "failed" }, { a: 40, b: 45, k: "run", end: "done" },
  ])
})
