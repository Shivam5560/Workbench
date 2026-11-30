import { afterEach, expect, test } from "vitest"
import { cleanup, render } from "@testing-library/react"
import { FeedList } from "./Feed"
import type { FeedItem } from "./reducer"

afterEach(cleanup)

test("tool rows show meta only when it is text", () => {
  const items = [
    { id: 1, kind: "tool", step: null, verb: "Ran", target: "mvn test", meta: "exit 0" },
    { id: 2, kind: "tool", step: null, verb: "Read", target: "a.py", meta: { tool: "Read", id: "t1" } },
  ] as unknown as FeedItem[]
  const { container } = render(<FeedList items={items} steps={[]} />)
  const rows = [...container.querySelectorAll("li")].map(li => li.textContent)
  expect(rows).toEqual(["Ran mvn test · exit 0", "Read a.py"])
})
