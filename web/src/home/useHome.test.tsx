import { afterEach, expect, test, vi } from "vitest"
import { renderHook, waitFor } from "@testing-library/react"
import { useHome } from "./useHome"

afterEach(() => { vi.unstubAllGlobals(); sessionStorage.clear() })

test("a 401 from the server marks the tab stale and keeps no token", async () => {
  sessionStorage.setItem("workbench.token", "old")
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ error: "bad token" }), { status: 401 })))
  const close = vi.fn()
  vi.stubGlobal("EventSource", class { static CONNECTING = 0; static CLOSED = 2; readyState = 0; close = close })
  const { result } = renderHook(() => useHome())
  await waitFor(() => expect(result.current.conn).toBe("stale"))
  expect(close).toHaveBeenCalled()
  expect(sessionStorage.getItem("workbench.token")).toBe("old") // not read from or written to anywhere new
})
