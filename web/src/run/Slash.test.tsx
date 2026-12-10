import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { useState } from "react"
import { SlashText, slashAt } from "./Slash"

vi.mock("../api", () => ({ api: vi.fn(async () => ({ commands: [
  { name: "code-review", description: "Review the diff", hint: "[pr]", insert: "/code-review " },
  { name: "openspec-propose", description: "Write a spec", hint: "", insert: "/openspec-propose " },
] })) }))
afterEach(cleanup)

test("slashAt finds the word being typed after / or $", () => {
  expect(slashAt("/co", 3)).toEqual({ start: 0, query: "co" })
  expect(slashAt("fix it /re", 10)).toEqual({ start: 7, query: "re" })
  expect(slashAt("a/b", 3)).toBeNull() // a path, not a command
})

function Box({ onKey }: { onKey?: () => void }) {
  const [v, setV] = useState("")
  return <SlashText aria-label="msg" value={v} onChange={setV} project="p" agent="claude-code" onKeyDown={onKey} />
}

test("typing / lists the commands; arrows and Enter insert one without sending", async () => {
  const sent = vi.fn()
  render(<Box onKey={sent} />)
  const box = screen.getByLabelText("msg") as HTMLTextAreaElement
  fireEvent.change(box, { target: { value: "/", selectionStart: 1 } })
  await waitFor(() => expect(screen.getAllByRole("option")).toHaveLength(2))
  fireEvent.change(box, { target: { value: "/spec", selectionStart: 5 } })
  expect(screen.getAllByRole("option").map(o => o.textContent)).toEqual(["/openspec-proposeWrite a spec"])
  fireEvent.keyDown(box, { key: "Enter" })
  expect(box.value).toBe("/openspec-propose ")
  expect(sent).not.toHaveBeenCalled()
  expect(screen.queryByRole("listbox")).toBeNull()
})

test("Esc closes the list and the next Enter goes to the box's own handler", async () => {
  const sent = vi.fn()
  render(<Box onKey={sent} />)
  const box = screen.getByLabelText("msg")
  fireEvent.change(box, { target: { value: "/c", selectionStart: 2 } })
  await waitFor(() => expect(screen.getByRole("listbox")).toBeTruthy())
  fireEvent.keyDown(box, { key: "Escape" })
  expect(screen.queryByRole("listbox")).toBeNull()
  fireEvent.keyDown(box, { key: "Enter" })
  expect(sent).toHaveBeenCalledTimes(1)
})
