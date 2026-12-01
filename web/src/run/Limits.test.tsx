import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen, waitFor } from "@testing-library/react"
import { api } from "../api"
import { Limits, untilReset } from "./Limits"

vi.mock("../api", () => ({
  api: vi.fn(async () => ({
    "claude-code": { at: 1, status: "allowed", windows: [
      { name: "5-hour", used: 0.51, resets_at: Date.now() / 1000 + 3600 * 2 + 600, status: "allowed" },
      { name: "Weekly", used: 1, resets_at: Date.now() / 1000 + 86400 * 3, status: "rejected" }] },
    "github-copilot": { at: 1, status: "allowed", windows: [
      { name: "This month", used: null, count: 3.5, credits: 2, resets_at: Date.now() / 1000 + 86400 * 5, status: "allowed" }] },
  })),
}))
afterEach(cleanup)

test("shows only the pipeline's agents: percent windows, Copilot's request count", async () => {
  render(<Limits agents={["github-copilot", "claude-code"]} />)
  await waitFor(() => expect(screen.getByText("51%")).toBeTruthy())
  expect(vi.mocked(api)).toHaveBeenCalledWith("/api/limits?agents=claude-code%2Cgithub-copilot")
  expect(screen.getByText(/resets in 2h 1\dm/)).toBeTruthy()
  expect(screen.getByText("Weekly").closest(".lim")!.className).toContain("full")
  expect(screen.getByText("3.5 req")).toBeTruthy()
  expect(screen.queryByText("Codex")).toBeNull()
})

test("no agents, no section", () => {
  const { container } = render(<Limits agents={[]} />)
  expect(container.innerHTML).toBe("")
})

test("time until reset", () => {
  expect(untilReset(1000 + 25 * 60, 1000)).toBe("in 25m")
  expect(untilReset(1000 + 3 * 86400, 1000)).toBe("in 3d")
})
