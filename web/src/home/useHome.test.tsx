import { afterEach, expect, test, vi } from "vitest"
import { renderHook, waitFor } from "@testing-library/react"
import { useHome } from "./useHome"

afterEach(() => { vi.unstubAllGlobals(); sessionStorage.clear() })

test("a restarted server is picked up again: no token, nothing goes stale", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ lines: [], recent: [] }), { status: 200 })))
  let opened = ""
  vi.stubGlobal("EventSource", class { static CONNECTING = 0; static CLOSED = 2; readyState = 0; close = vi.fn()
    constructor(url: string) { opened = url } })
  const { result } = renderHook(() => useHome())
  await waitFor(() => expect(result.current.home).toEqual({ lines: [], recent: [] }))
  expect(opened).toBe("/api/events")
  expect((fetch as any).mock.calls[0][1].headers.get("X-Workbench-Token")).toBeNull()
})
