import { useCallback, useEffect, useReducer, useRef, useState } from "react"
import { api, token } from "../api"
import type { Values } from "../fields/Fields"
import { applyEvent, ENDED, fromSnapshot, type RunUI, type ServerEvent, type Snapshot } from "./reducer"

type Action = { snap: Snapshot } | { events: ServerEvent[] }
const reduce = (s: RunUI | null, a: Action): RunUI | null =>
  "snap" in a ? fromSnapshot(a.snap) : s && a.events.reduce(applyEvent, s)

const RETRY_MS = 3000 // reconnect after the server went away (EventSource gives up on a non-200, e.g. a new token)
const QUIET_MS = 1500 // an ended run's stream is closed once its replay has gone quiet
const BATCH_MS = 50 // events arriving within this window are drawn together: one render, not one per event

// Loads the snapshot, then replays and follows the run's events. The SSE stream never ends on its own,
// so it is closed on unmount and once the run has ended (and reopened for a follow-up).
export function useRun(runId: number) {
  const [state, dispatch] = useReducer(reduce, null)
  const [error, setError] = useState("")
  const conn = useRef({ open: () => {}, settle: () => {}, busy: 0 })

  useEffect(() => {
    let es: EventSource | null = null, retry = 0, quiet = 0, last = 0, ended = false, gone = false
    let queue: ServerEvent[] = [], batch = 0
    const flush = () => { batch = 0; const events = queue; queue = []; dispatch({ events }) }
    const closeIfQuiet = () => {
      clearTimeout(quiet)
      if (ended && !conn.current.busy) quiet = window.setTimeout(() => { es?.close(); es = null }, QUIET_MS)
    }
    const open = () => {
      if (gone || es) return
      es = new EventSource(`/api/runs/${runId}/events?t=${encodeURIComponent(token())}&after=${last}`)
      es.onmessage = m => {
        const e: ServerEvent = JSON.parse(m.data)
        last = Math.max(last, e.seq)
        if (e.kind === "run_status") ended = ENDED.includes(e.data.status)
        queue.push(e)
        if (!batch) batch = window.setTimeout(flush, BATCH_MS) // a timer, so a hidden tab keeps up too
        closeIfQuiet()
      }
      es.onerror = () => {
        if (es?.readyState !== EventSource.CLOSED) return // the browser retries by itself, with Last-Event-ID
        es = null
        retry = window.setTimeout(open, RETRY_MS)
      }
    }
    conn.current.open = open
    conn.current.settle = closeIfQuiet
    api<Snapshot>(`/api/runs/${runId}`)
      .then(snap => { if (!gone) { dispatch({ snap }); open() } })
      .catch(e => setError(String(e.message ?? e)))
    return () => { gone = true; es?.close(); clearTimeout(retry); clearTimeout(quiet); clearTimeout(batch) }
  }, [runId])

  const call = useCallback(async (path: string, body?: object) => {
    setError("")
    try {
      await api(`/api/runs/${runId}${path}`, { method: "POST", body: body && JSON.stringify(body) })
    } catch (e: any) {
      setError(String(e.message ?? e))
      throw e
    }
  }, [runId])

  const step = (id: string) => `/steps/${encodeURIComponent(id)}`
  return {
    state, error,
    answer: (askId: string, decision: string, note?: string, values?: Values) => call("/answer", { ask_id: askId, decision, note: note ?? null, values: values ?? null }),
    // to: a running subagent's name; the step's main agent forwards it
    send: (stepId: string, text: string, to?: string) => call(step(stepId) + "/messages", { text, to: to ?? null }).catch(() => {}),
    stopSub: (stepId: string, task: string) => call(`${step(stepId)}/subagents/${encodeURIComponent(task)}/stop`).catch(() => {}),
    followUp: async (stepId: string, text: string) => {
      conn.current.busy++
      conn.current.open() // a follow-up on an ended run streams its reply on a reopened connection
      try { await call(step(stepId) + "/follow-up", { text }) } catch { /* shown as error */ }
      conn.current.busy--
      conn.current.settle()
    },
    pause: () => call("/pause").catch(() => {}),
    resume: () => call("/resume").catch(() => {}),
    stop: () => call("/stop").catch(() => {}),
  }
}
