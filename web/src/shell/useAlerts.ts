import { useCallback, useEffect, useRef, useState } from "react"
import type { HomeJson } from "../api"
import { alertsOn, askAlert, beep, notify } from "./alerts"

export type ToastInfo = { no: string; title: string; sub: string; runId: number; key: string }
const TOAST_MS = 4200
const defaults = { beep, notify, hidden: () => document.hidden }

// A new ask raises a toast (never on a run view) and, with the tab hidden and alerts on, a sound and a notification.
// Asks already open when the first lines arrive are only recorded, so a reload doesn't shout.
export function useAlerts({ lines, onRunView, openRun, deps = defaults }: {
  lines: HomeJson["lines"] | undefined; onRunView: boolean; openRun: (key: string, id: number) => void
  deps?: { beep: () => void; notify: (t: string, b: string, tag: string) => void; hidden: () => boolean }
}) {
  const [toast, setToast] = useState<ToastInfo | null>(null)
  const seen = useRef<Set<string> | null>(null)
  const timer = useRef(0)
  const dismiss = useCallback(() => { clearTimeout(timer.current); setToast(null) }, [])
  const review = () => { if (toast) openRun(toast.key, toast.runId); dismiss() }

  useEffect(() => {
    if (!lines) return
    const first = seen.current === null
    const set = (seen.current ??= new Set())
    for (const l of lines) {
      const a = l.run?.ask
      if (!a || set.has(a.ask_id)) continue
      set.add(a.ask_id)
      if (first) continue
      const { title, sub } = askAlert(a)
      if (!onRunView) {
        setToast({ no: a.no ?? "", title, sub, runId: l.run!.id, key: l.key })
        clearTimeout(timer.current)
        timer.current = window.setTimeout(() => setToast(null), TOAST_MS)
      }
      if (deps.hidden() && alertsOn()) { deps.beep(); deps.notify(title, sub, a.ask_id) }
    }
  }, [lines, onRunView, deps])
  useEffect(() => () => clearTimeout(timer.current), [])

  return { toast, dismiss, review }
}
