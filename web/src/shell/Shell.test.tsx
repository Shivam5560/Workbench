import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { ShellFoot } from "./Shell"

beforeEach(() => localStorage.clear())
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const agents = [{ name: "claude-code", label: "Claude Code", available: true, reason: "" }]
function notification(permission: string) {
  const request = vi.fn(async () => "granted")
  vi.stubGlobal("Notification", Object.assign(vi.fn(), { permission, requestPermission: request }))
  return request
}

test("the first click on Alerts on asks the browser for permission instead of muting", () => {
  const request = notification("default")
  render(<ShellFoot conn="live" agents={agents} />)
  fireEvent.click(screen.getByRole("button", { name: "Alerts on" }))
  expect(request).toHaveBeenCalledTimes(1)
  expect(screen.getByRole("button", { name: "Alerts on" })).toBeTruthy()
})

test("with permission settled, the button mutes and unmutes", () => {
  const request = notification("granted")
  render(<ShellFoot conn="live" agents={agents} />)
  fireEvent.click(screen.getByRole("button", { name: "Alerts on" }))
  expect(screen.getByRole("button", { name: "Alerts muted" })).toBeTruthy()
  fireEvent.click(screen.getByRole("button", { name: "Alerts muted" }))
  expect(screen.getByRole("button", { name: "Alerts on" })).toBeTruthy()
  expect(request).not.toHaveBeenCalled()
})

test("the status line and the mute button carry their text as a label and title", () => {
  notification("granted")
  render(<ShellFoot conn="live" agents={agents} />)
  expect(screen.getByRole("status").getAttribute("aria-label")).toBe("Claude Code connected")
  expect(screen.getByRole("status").getAttribute("title")).toBe("Claude Code connected")
  expect(screen.getByRole("button", { name: "Alerts on" }).getAttribute("title")).toBe("Alerts on")
})

test("a stale tab says Workbench restarted, in grey", () => {
  render(<ShellFoot conn="stale" agents={null} />)
  const s = screen.getByRole("status")
  expect(s.textContent).toBe("Workbench restarted. Use the new tab or the link in your terminal.")
  expect(s.querySelector("i")!.className).toBe("off")
})

test("the foot names the project's agent", () => {
  const { unmount } = render(<ShellFoot conn="live" agents={[{ name: "codex", label: "Codex", available: true, reason: "" }]} agent="codex" />)
  expect(screen.getByRole("status").textContent).toBe("Codex connected")
  unmount()
  render(<ShellFoot conn="live" agents={[]} agent="github-copilot" />)
  expect(screen.getByRole("status").textContent).toBe("GitHub Copilot not found")
})

test("the theme is Dark or Light only, dark by default, and is remembered", () => {
  localStorage.removeItem("workbench.theme")
  render(<ShellFoot conn="live" agents={agents} />)
  const dark = screen.getByRole("radio", { name: /Dark/ }), light = screen.getByRole("radio", { name: /Light/ })
  expect(screen.getAllByRole("radio")).toHaveLength(2)
  expect(dark.getAttribute("aria-checked")).toBe("true")
  fireEvent.click(light)
  expect(document.documentElement.dataset.theme).toBe("light")
  expect(localStorage.getItem("workbench.theme")).toBe("light")
  expect(light.getAttribute("aria-checked")).toBe("true")
  fireEvent.click(dark)
  expect(document.documentElement.dataset.theme).toBe("dark")
  expect(localStorage.getItem("workbench.theme")).toBe("dark")
})
