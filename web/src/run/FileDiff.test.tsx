import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { getDiff } from "../api"
import { FileDiff } from "./FileDiff"

vi.mock("../api", () => ({ getDiff: vi.fn() }))
afterEach(cleanup)

const DIFF = "diff --git a/x.py b/x.py\nindex 1..2 100644\n--- a/x.py\n+++ b/x.py\n@@ -1,2 +1,2 @@\n keep\n-old\n+new\n"

test("a changed file opens its diff on click, colored by line", async () => {
  vi.mocked(getDiff).mockResolvedValue({ path: "x.py", diff: DIFF })
  const { container } = render(<ul><FileDiff runId={3} path="x.py" counts={[1, 1]} tick={0} /></ul>)
  expect(getDiff).not.toHaveBeenCalled() // nothing fetched until you open it
  fireEvent.click(screen.getByRole("button", { expanded: false }))
  await screen.findByText("+new")
  expect(getDiff).toHaveBeenCalledWith(3, "x.py")
  expect(container.querySelector(".fd-body .a")!.textContent).toContain("+new")
  expect(container.querySelector(".fd-body .d")!.textContent).toContain("-old")
  expect(container.querySelector(".fd-body")!.textContent).not.toContain("index 1..2") // git headers dropped
})

test("an error from the server is shown in place", async () => {
  vi.mocked(getDiff).mockRejectedValue(new Error("Workbench doesn't show secret files."))
  render(<ul><FileDiff runId={3} path=".env" counts={[1, 0]} tick={0} /></ul>)
  fireEvent.click(screen.getByRole("button"))
  expect(await screen.findByText("Workbench doesn't show secret files.")).toBeTruthy()
})
