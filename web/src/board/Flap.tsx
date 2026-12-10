// Split-flap lettering: one cell per character. A cell turns over when its character changes on a live update,
// never on the first render. Screen readers and tests read the plain text; the cells are decoration.
import { useRef } from "react"
import "./board.css"

// decor: the words are said next to it already, so screen readers skip the flap.
export function Flap({ text, size, tone, className, decor }: { text: string; size?: number; tone?: "amber" | "blue" | "red" | "green" | "dim"; className?: string; decor?: boolean }) {
  const chars = (size ? text.padEnd(size).slice(0, size) : text).toUpperCase().split("")
  const last = useRef<string[] | null>(null), at = useRef<number[]>([])
  const now = Date.now()
  if (last.current) chars.forEach((c, i) => { if (last.current![i] !== c) at.current[i] = now })
  last.current = chars
  return (
    <span className={["flap", tone, className].filter(Boolean).join(" ")} aria-hidden={decor || undefined}>
      {!decor && <span className="sr">{text}</span>}
      <span className="cells" aria-hidden="true">
        {chars.map((c, i) => {
          const turning = now - (at.current[i] ?? -Infinity) < 450
          return <i key={i} className={turning ? "turn" : undefined} style={turning ? { animationDelay: `${i * 22}ms` } : undefined}>{c === " " ? " " : c}</i>
        })}
      </span>
    </span>
  )
}
