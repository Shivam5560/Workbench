import { afterEach, expect, test } from "vitest"
import { cleanup, render } from "@testing-library/react"
import { Markdown } from "./Markdown"

afterEach(cleanup)
const md = (t: string) => render(<Markdown text={t} />).container

test("headings, bold, italic, code and links render as elements", () => {
  const c = md("## Result\nThe **tests** pass in `pytest` and *fast*. See [docs](https://x.dev) or [local](file:///etc/passwd).")
  expect(c.querySelector("h4")!.textContent).toBe("Result")
  expect(c.querySelector("strong")!.textContent).toBe("tests")
  expect(c.querySelector("em")!.textContent).toBe("fast")
  expect(c.querySelector("code")!.textContent).toBe("pytest")
  expect(c.querySelectorAll("a")).toHaveLength(1) // only http(s) links become links
  expect(c.querySelector("a")!.getAttribute("rel")).toContain("noopener")
  expect(c.textContent).toContain("local")
})

test("lists, tables, quotes and code fences", () => {
  const c = md("- one\n- two\n  more\n\n1. first\n2. second\n\n| A | B |\n|---|:-:|\n| 1 | `2` |\n\n> quoted\n\n```py\nx = 1\n```")
  expect([...c.querySelectorAll("ul li")].map(li => li.textContent)).toEqual(["one", "two more"])
  expect(c.querySelectorAll("ol li")).toHaveLength(2)
  expect([...c.querySelectorAll("th")].map(t => t.textContent)).toEqual(["A", "B"])
  expect(c.querySelector("td code")!.textContent).toBe("2")
  expect(c.querySelector("blockquote")!.textContent).toBe("quoted")
  expect(c.querySelector("pre")!.textContent).toBe("x = 1")
})

test("markup from an agent stays text, and odd input never hangs", () => {
  const c = md("<img src=x onerror=alert(1)> snake_case_name and 2*3*4\n#nospace\n|")
  expect(c.querySelector("img")).toBeNull()
  expect(c.querySelector("em")).toBeNull()
  expect(c.textContent).toContain("<img src=x onerror=alert(1)>")
})
