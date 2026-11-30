import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { Machines } from "./Machines"

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

test("adding a machine saves it, then tests it and shows the answer", async () => {
  const calls: string[] = []
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    calls.push(`${init.method ?? "GET"} ${url}`)
    const box = { name: "box", host: "me@box", folder: ".workbench/work" }
    if (init.method === "PUT") return new Response(JSON.stringify([box]))
    if (init.method === "POST") return new Response(JSON.stringify({ ok: true, system: "Linux x86_64", folder: "/home/me/w", error: "" }))
    return new Response("[]")
  }))
  render(<Machines />)
  await screen.findByText(/No machines yet/)
  fireEvent.click(screen.getByRole("button", { name: "Add a machine…" }))
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "box" } })
  fireEvent.change(screen.getByLabelText("SSH destination"), { target: { value: "me@box" } })
  fireEvent.click(screen.getByRole("button", { name: "Add and test" }))
  expect(await screen.findByText("Ready: Linux x86_64, folder /home/me/w")).toBeTruthy()
  expect(calls).toEqual(["GET /api/machines", "PUT /api/machines/box", "POST /api/machines/box/test"])
})
