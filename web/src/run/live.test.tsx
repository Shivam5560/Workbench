import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen, waitFor } from "@testing-library/react"
import { Transcript } from "./Transcript"

const calls: number[] = []
const all = [{ ts: 1, kind: "text", text: "one" }, { ts: 2, kind: "text", text: "two" }, { ts: 3, kind: "text", text: "three" }]
const server = vi.hoisted(() => ({ have: 1, release: [] as (() => void)[] }))
vi.mock("../api", () => ({
  getTranscript: vi.fn((_run: number, _step: string, after: number) => new Promise(done => {
    calls.push(after)
    server.release.push(() => done(all.slice(after, server.have)))
  })),
}))
afterEach(cleanup)

test("a burst of events asks for the transcript once at a time, and only for what is new", async () => {
  const { rerender } = render(<Transcript runId={1} step="a" tick={0} />)
  for (let tick = 1; tick < 50; tick++) rerender(<Transcript runId={1} step="a" tick={tick} />)
  expect(calls).toEqual([0]) // one request in flight, however many events arrived
  server.release.shift()!()
  await screen.findByText("one")
  server.have = 3
  await waitFor(() => expect(calls).toEqual([0, 1]))
  server.release.shift()!()
  await screen.findByText("three")
  expect(screen.getAllByText("one")).toHaveLength(1)
})
