import { useCallback, useEffect, useRef, useState } from "react"
import { ApiError, getHome, token, type HomeJson } from "../api"

export type Conn = "live" | "reconnecting" | "offline" | "stale" // stale: the server answers but no longer knows this tab's token
const RETRY_MS = 3000   // reopen after the server went away (EventSource gives up on a non-200, e.g. a new token)
const BURST_MS = 250    // events inside this window cause one refetch
const OFFLINE_MS = 30_000

// The one global stream: /api/events says "something changed", so refetch /api/home once per burst.
// `tick` counts events, for views that refetch their own data (history, the project page).
export function useHome() {
  const [home, setHome] = useState<HomeJson | null>(null)
  const [conn, setConn] = useState<Conn>("live")
  const [tick, setTick] = useState(0)
  const doRefresh = useRef(() => {})

  useEffect(() => {
    let es: EventSource | null = null, retry = 0, burst = 0, offline = 0, gone = false, stale = false
    const goStale = () => { stale = true; es?.close(); es = null; clearTimeout(retry); clearTimeout(offline); setConn("stale") }
    const refresh = () => {
      getHome().then(h => { if (!gone) setHome(h) }).catch(e => {
        if (!gone && e instanceof ApiError && e.status === 401) goStale() // a restarted server: nothing here will work again
        // anything else: the connection state tells the story
      })
    }
    doRefresh.current = refresh
    const open = () => {
      if (gone || stale || es) return
      es = new EventSource(`/api/events?t=${encodeURIComponent(token())}`)
      es.onopen = () => { clearTimeout(offline); offline = 0; setConn("live"); refresh() }
      es.onmessage = () => {
        setTick(t => t + 1)
        if (!burst) burst = window.setTimeout(() => { burst = 0; refresh() }, BURST_MS)
      }
      es.onerror = () => {
        if (stale) return
        setConn(c => (c === "offline" ? c : "reconnecting"))
        if (!offline) offline = window.setTimeout(() => setConn("offline"), OFFLINE_MS)
        if (es?.readyState === EventSource.CLOSED) { es = null; retry = window.setTimeout(open, RETRY_MS) }
      }
    }
    refresh(); open()
    window.addEventListener("focus", refresh)
    return () => { gone = true; es?.close(); clearTimeout(retry); clearTimeout(burst); clearTimeout(offline); window.removeEventListener("focus", refresh) }
  }, [])

  const refresh = useCallback(() => doRefresh.current(), [])
  return { home, conn, tick, refresh }
}
