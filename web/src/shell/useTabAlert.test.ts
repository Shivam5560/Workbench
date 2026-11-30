import { afterEach, expect, test } from "vitest"
import { cleanup, renderHook } from "@testing-library/react"
import { useTabAlert } from "./useTabAlert"

afterEach(cleanup)

const icon = () => document.querySelector<HTMLLinkElement>("link[rel=icon]")!.getAttribute("href")

test("tab title shows the count while lines need you and restores after", () => {
  const { rerender } = renderHook(({ n }) => useTabAlert(n, "Run 27 · Workbench"), { initialProps: { n: 0 } })
  expect(document.title).toBe("Run 27 · Workbench")
  expect(icon()).toBe("/favicon.svg")
  rerender({ n: 2 })
  expect(document.title).toBe("(2) Your turn · Workbench")
  expect(icon()).toBe("/favicon-alert.svg")
  rerender({ n: 0 })
  expect(document.title).toBe("Run 27 · Workbench")
  expect(icon()).toBe("/favicon.svg")
})
