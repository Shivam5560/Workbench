import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { useState } from "react"
import { FieldInputs, cleanValues, initialValues, missingRequired, type FieldJson, type Values } from "./Fields"

afterEach(cleanup)

const f = (o: Partial<FieldJson> & Pick<FieldJson, "id" | "kind">): FieldJson =>
  ({ label: o.id, required: false, help: null, default: null, options: [], ...o })
const opts = [{ label: "Red", description: null }, { label: "Blue", description: "cool" }]
const all: FieldJson[] = [
  f({ id: "t", kind: "text", label: "Ticket", required: true, help: "ABC-1" }),
  f({ id: "l", kind: "longtext", label: "Notes" }),
  f({ id: "c", kind: "choice", label: "Colour", options: opts }),
  f({ id: "m", kind: "multichoice", label: "Tints", options: opts }),
  f({ id: "k", kind: "links", label: "Links" }),
  f({ id: "p", kind: "files", label: "Docs" }),
  f({ id: "y", kind: "yesno", label: "Ship it" }),
]

function Harness({ fields, pick = async () => [], onValues }: { fields: FieldJson[]; pick?: () => Promise<string[]>; onValues?: (v: Values) => void }) {
  const [v, setV] = useState<Values>(initialValues(fields))
  return <FieldInputs fields={fields} values={v} pickFiles={pick} idPrefix="x" onChange={n => { setV(n); onValues?.(n) }} />
}

test("each kind renders its control and reports changes", () => {
  let last: Values = {}
  render(<Harness fields={all} onValues={v => { last = v }} />)
  const t = screen.getByLabelText("Ticket *") as HTMLInputElement
  expect(t.getAttribute("aria-required")).toBe("true")
  expect(t.placeholder).toBe("ABC-1")
  fireEvent.change(t, { target: { value: "ABC-1" } })
  expect(last.t).toBe("ABC-1")
  fireEvent.change(screen.getByLabelText("Notes"), { target: { value: "hi" } })
  expect(last.l).toBe("hi")
  fireEvent.change(screen.getByLabelText("Colour"), { target: { value: "Blue" } })
  expect(last.c).toBe("Blue")
  fireEvent.click(screen.getByLabelText(/Blue/))
  expect(last.m).toEqual(["Blue"])
  fireEvent.click(screen.getByRole("button", { name: "Add" }))
  fireEvent.change(screen.getByLabelText("Links 1"), { target: { value: "http://a" } })
  expect(last.k).toEqual(["http://a"])
  fireEvent.click(screen.getByRole("button", { name: "Remove Links 1" }))
  expect(last.k).toEqual([])
  fireEvent.click(screen.getByLabelText("Ship it"))
  expect(last.y).toBe(true)
})

test("files: Choose files appends picked paths, Remove drops one", async () => {
  let last: Values = {}
  const pick = vi.fn().mockResolvedValueOnce(["C:/a/one.txt"]).mockResolvedValueOnce(["C:/a/two.txt"])
  render(<Harness fields={[f({ id: "p", kind: "files", label: "Docs" })]} pick={pick} onValues={v => { last = v }} />)
  fireEvent.click(screen.getByRole("button", { name: "Choose files" }))
  await screen.findByText("C:/a/one.txt")
  fireEvent.click(screen.getByRole("button", { name: "Choose files" }))
  await screen.findByText("C:/a/two.txt")
  expect(last.p).toEqual(["C:/a/one.txt", "C:/a/two.txt"])
  expect(screen.getByText("C:/a/one.txt").className).toContain("mono")
  fireEvent.click(screen.getByRole("button", { name: "Remove C:/a/one.txt" }))
  await waitFor(() => expect(last.p).toEqual(["C:/a/two.txt"]))
})

test("missingRequired and cleanValues", () => {
  const fs = [f({ id: "j", kind: "text", label: "Jira ticket", required: true }), f({ id: "o", kind: "files" }), f({ id: "y", kind: "yesno" }), f({ id: "c", kind: "choice", default: "A" })]
  const v = initialValues(fs)
  expect(v).toEqual({ j: "", o: [], y: false, c: "A" })
  expect(missingRequired(fs, v)).toEqual(["Jira ticket"])
  expect(cleanValues(fs, v)).toEqual({ y: false, c: "A" })
  expect(missingRequired(fs, { ...v, j: "X" })).toEqual([])
  expect(initialValues(fs, { j: "prior" }).j).toBe("prior")
})

test("blank link rows are dropped and do not satisfy a required links field", () => {
  const fs = [f({ id: "k", kind: "links", label: "Links", required: true })]
  expect(cleanValues(fs, { k: ["https://a.b", "", "  "] })).toEqual({ k: ["https://a.b"] })
  expect(cleanValues(fs, { k: [""] })).toEqual({})
  expect(missingRequired(fs, { k: [""] })).toEqual(["Links"])
})
