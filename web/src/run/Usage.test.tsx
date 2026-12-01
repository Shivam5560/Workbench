import { afterEach, expect, test } from "vitest"
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react"
import { Usage, addRows, type UsageRow } from "./Usage"

afterEach(cleanup)

const row = (over: Partial<UsageRow> = {}): UsageRow => ({ model: "gpt-6-luna", input: 8366, cached: 29440, write: 0, output: 59,
  usd: 0.0011605, rates: { input: 0.1, cached: 0.01, write: 0.125, output: 0.5 }, ...over })

test("hovering shows each kind of token with its rate and cost, then the total", () => {
  render(<Usage label="Tokens" rows={[row()]}><b>37.9k</b></Usage>)
  expect(screen.queryByRole("tooltip")).toBeNull()
  fireEvent.mouseEnter(screen.getByLabelText("Tokens"))
  const tip = screen.getByRole("tooltip")
  expect(within(tip).getByRole("row", { name: /Cached input/ }).textContent).toBe("Cached input29,440$0.01$0.00029")
  expect(within(tip).getByRole("row", { name: /Cache write/ }).textContent).toBe("Cache write0$0.125$0")
  expect(within(tip).getByRole("row", { name: /Total/ }).textContent).toBe("Total37,865$0.0012")
  fireEvent.mouseLeave(screen.getByLabelText("Tokens"))
  expect(screen.queryByRole("tooltip")).toBeNull()
})

test("focus opens it too, and unknown rates and cost stay unknown", () => {
  render(<Usage label="Cost" rows={[row({ rates: null, usd: null })]}><b>–</b></Usage>)
  fireEvent.focus(screen.getByLabelText("Cost"))
  expect(screen.getByRole("row", { name: /Output/ }).textContent).toBe("Output59––")
})

test("it opens upwards near the bottom of the window", () => {
  render(<Usage label="Cost" rows={[row()]}><b>$1</b></Usage>)
  const el = screen.getByLabelText("Cost")
  el.getBoundingClientRect = () => ({ top: window.innerHeight - 40, bottom: window.innerHeight - 20, left: 10 }) as DOMRect
  fireEvent.mouseEnter(el)
  expect(screen.getByRole("tooltip").style.bottom).toBe("40px")
})

test("rows add up by model; rates stay only when they all agree", () => {
  const long = row({ rates: { input: 0.2, cached: 0.02, write: 0.25, output: 0.75 } })
  expect(addRows([row()], [row()]).map(r => [r.input, r.rates])).toEqual([[16732, row().rates]])
  const got = addRows([row()], [row(), long])
  expect(got.map(r => [r.input, r.output, r.rates])).toEqual([[25098, 177, null]])
})
