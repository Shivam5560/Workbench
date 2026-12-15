import { afterEach, expect, test } from "vitest"
import { cleanup, render } from "@testing-library/react"
import { LineMap } from "./LineMap"
import { KIND_SUB, type StationIn } from "./layout"

afterEach(cleanup)

const st = (id: string, no: string, type: StationIn["type"]): StationIn =>
  ({ id, no, name: id, type, parallelGroup: null, backTo: null, state: "wait", sub: "" })

test("each kind has its shape and glyph", () => {
  const { container: c } = render(<LineMap lineColor="sky" stations={[st("a", "01", "agent"), st("b", "02", "gate"), st("c", "03", "check"), st("d", "04", "action"), st("e", "05", "input")]} />)
  const g = (id: string) => c.querySelector(`[data-step="${id}"]`)!
  expect(g("e").querySelector("rect.c")!.getAttribute("rx")).toBe("7")
  expect(g("b").querySelector("rect.c")!.getAttribute("rx")).toBe("14")
  expect(g("a").querySelector("circle.c")).toBeTruthy()
  expect(g("a").querySelector("text.no")!.textContent).toBe("01")
  expect(g("c").querySelector(".glyph text")!.textContent).toBe("$")
  expect(g("d").querySelector('.glyph[data-kind="action"] path')).toBeTruthy()
  expect(g("e").querySelectorAll('.glyph[data-kind="input"] rect')).toHaveLength(3)
  expect(g("e").getAttribute("aria-label")).toBe("05 e")
})

test("the kind is the sub line fallback", () => {
  expect(KIND_SUB).toEqual({ agent: "", gate: "Gate", check: "Check", action: "Action", input: "Input" })
})

test("the editor map colours and names each stage, and wraps long names", () => {
  const stations = [{ ...st("a", "01", "agent"), name: "Gather the requirement", stage: "Intake" }, { ...st("b", "02", "gate"), stage: "Define", backTo: "a" }]
  const { container: c } = render(<LineMap lineColor="sky" stations={stations} edit={{ onInsert: () => {} }} />)
  const g = (id: string) => c.querySelector<SVGGElement>(`[data-step="${id}"]`)!
  expect(g("a").style.getPropertyValue("--line")).toBe("var(--stage-1)")
  expect(g("b").style.getPropertyValue("--line")).toBe("var(--stage-2)")
  expect([...c.querySelectorAll("[data-stage] text")].map(t => t.textContent)).toEqual(["INTAKE", "DEFINE"])
  expect([...g("a").querySelectorAll("text.n")].map(t => t.textContent)).toEqual(["Gather the", "requirement"])
  expect(c.querySelector(".plus circle")!.getAttribute("cy")).toBe("96")
})
