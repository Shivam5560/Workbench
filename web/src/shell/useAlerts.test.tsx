import { act } from "react"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react"
import type { HomeJson } from "../api"
import { alertsOn, askAlert, setAlertsOn } from "./alerts"
import { Toast } from "./Toast"
import { useAlerts } from "./useAlerts"
import { useTabAlert } from "./useTabAlert"

beforeEach(() => { localStorage.clear(); vi.useFakeTimers() })
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals() })

type Ask = NonNullable<HomeJson["lines"][number]["run"]>["ask"]
const ask = (o: Partial<NonNullable<Ask>>): NonNullable<Ask> => ({ ask_id: "a1", kind: "gate", step_id: "s", no: "10", name: "Sign-off", tool: null, ...o })
const lines = (...asks: NonNullable<Ask>[]) => asks.map((a, i) => ({ key: "p" + i, run: { id: 7 + i, ask: a } })) as unknown as HomeJson["lines"]

test("askAlert copy", () => {
  expect(askAlert(ask({ kind: "permission", name: "Write tests", tool: "Bash" }))).toEqual({ title: "Write tests needs you", sub: "Asking to run a command" })
  expect(askAlert(ask({ kind: "permission", name: "Write tests", tool: null })).sub).toBe("Asking to run a command")
  expect(askAlert(ask({ kind: "permission", name: "Implement", tool: "Read" })).sub).toBe("Asking to use Read")
  expect(askAlert(ask({ kind: "gate" }))).toEqual({ title: "Ready for your sign-off", sub: "Waiting for your decision" })
  expect(askAlert(ask({ kind: "check_failed", name: "Run tests" }))).toEqual({ title: "Run tests failed", sub: "Retry it or stop the run" })
  expect(askAlert(ask({ kind: "budget" }))).toEqual({ title: "The run has used its budget", sub: "Allow $5.00 more or stop it" })
  expect(askAlert(ask({ kind: "folder", name: "Implement", tool: "Read" }))).toEqual({ title: "Implement needs you", sub: "Wants to read a linked folder" })
  expect(askAlert(ask({ kind: "folder", name: "Implement", tool: "Edit", write: true })).sub).toBe("Wants to change files in a linked folder")
})

test("alerts once per new ask and respects mute", () => {
  const deps = { beep: vi.fn(), notify: vi.fn(), hidden: () => true }
  const open = vi.fn()
  const { rerender } = renderHook(({ l }) => useAlerts({ lines: l, onRunView: true, openRun: open, deps }), { initialProps: { l: lines(ask({})) } })
  expect(deps.beep).not.toHaveBeenCalled()
  rerender({ l: lines(ask({}), ask({ ask_id: "a2" })) })
  expect(deps.beep).toHaveBeenCalledTimes(1)
  expect(deps.notify).toHaveBeenCalledWith("Ready for your sign-off", "Waiting for your decision", "a2")
  rerender({ l: lines(ask({}), ask({ ask_id: "a2" })) })
  expect(deps.beep).toHaveBeenCalledTimes(1)
  setAlertsOn(false)
  expect(alertsOn()).toBe(false)
  rerender({ l: lines(ask({ ask_id: "a3" })) })
  expect(deps.beep).toHaveBeenCalledTimes(1)
  expect(deps.notify).toHaveBeenCalledTimes(1)
})

test("toast only away from a run view, hides after 4.2 s", () => {
  const deps = { beep: vi.fn(), notify: vi.fn(), hidden: () => false }
  const open = vi.fn()
  const { result, rerender } = renderHook(({ on, l }) => useAlerts({ lines: l, onRunView: on, openRun: open, deps }), { initialProps: { on: true, l: lines() } })
  rerender({ on: true, l: lines(ask({ ask_id: "a1" })) })
  expect(result.current.toast).toBeNull()
  rerender({ on: false, l: lines(ask({ ask_id: "a1" }), ask({ ask_id: "a2" })) })
  expect(result.current.toast).toMatchObject({ no: "10", title: "Ready for your sign-off", sub: "Waiting for your decision", runId: 8 })
  expect(deps.beep).not.toHaveBeenCalled() // tab is visible
  act(() => { vi.advanceTimersByTime(4200) })
  expect(result.current.toast).toBeNull()
})

test("Review opens the run", () => {
  const onReview = vi.fn()
  render(<Toast toast={{ no: "07", title: "Write tests needs you", sub: "Asking to run a command", runId: 3, key: "p" }} onReview={onReview} />)
  expect(screen.getByRole("status").textContent).toContain("Write tests needs you")
  fireEvent.click(screen.getByRole("button", { name: "Review" }))
  expect(onReview).toHaveBeenCalled()
})

test("tab title counts lines that need you", () => {
  const icon = () => document.querySelector<HTMLLinkElement>("link[rel=icon]")!.getAttribute("href")
  const { rerender } = renderHook(({ n }) => useTabAlert(n, "Workbench"), { initialProps: { n: 2 } })
  expect(document.title).toBe("(2) Your turn · Workbench")
  expect(icon()).toBe("/favicon-alert.svg")
  rerender({ n: 0 })
  expect(document.title).toBe("Workbench")
  expect(icon()).toBe("/favicon.svg")
})
