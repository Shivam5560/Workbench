import { useEffect, useState } from "react"
import type { ToastInfo } from "./useAlerts"

export function Toast({ toast, onReview }: { toast: ToastInfo | null; onReview: () => void }) {
  // Keep the last toast for its short exit animation after it is cleared.
  const [last, setLast] = useState(toast)
  useEffect(() => {
    if (toast) return setLast(toast)
    const t = setTimeout(() => setLast(null), 180)
    return () => clearTimeout(t)
  }, [toast])
  const shown = toast ?? last
  if (!shown) return null
  return (
    <div className={"toast" + (toast ? "" : " out")} role="status">
      <i className="bullet">{shown.no}</i>
      <div><b>{shown.title}</b><span>{shown.sub}</span></div>
      <button type="button" onClick={onReview}>Review</button>
    </div>
  )
}
