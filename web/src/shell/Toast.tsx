import type { ToastInfo } from "./useAlerts"

export function Toast({ toast, onReview }: { toast: ToastInfo | null; onReview: () => void }) {
  if (!toast) return null
  return (
    <div className="toast" role="status">
      <i className="bullet">{toast.no}</i>
      <div><b>{toast.title}</b><span>{toast.sub}</span></div>
      <button type="button" onClick={onReview}>Review</button>
    </div>
  )
}
