// The inline "drop your edits?" bar. It takes focus when shown, so keyboard and screen-reader users land on it.
import { useEffect, useRef } from "react"

export function ConfirmBar({ message, onDiscard, onKeep }: { message: string; onDiscard: () => void; onKeep: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => ref.current?.focus(), [])
  return (
    <div className="unsaved" role="alert" tabIndex={-1} ref={ref}><span>{message}</span>
      <button className="gbtn" type="button" onClick={onDiscard}>Discard changes</button>
      <button className="gbtn" type="button" onClick={onKeep}>Keep editing</button></div>
  )
}
