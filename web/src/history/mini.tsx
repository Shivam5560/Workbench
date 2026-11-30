import type { CSSProperties } from "react"
import type { LineName } from "../shell/Shell"

// The prototype's mini(): a row of stations on a track. d done, r running, a asking you, f failed, w not reached.
export function Mini({ states, line, width }: { states: string; line: LineName; width: number }) {
  const n = states.length, gap = n > 1 ? (width - 12) / (n - 1) : 0, x = (i: number) => 6 + i * gap
  return (
    <svg className="mini" width={width} height={18} viewBox={`0 0 ${width} 18`} style={{ "--lc": `var(--line-${line})` } as CSSProperties} aria-hidden="true">
      {[...states].slice(0, -1).map((s, i) => {
        const solid = s === "d" && "dra".includes(states[i + 1])
        return <g key={i}><path className="tk" d={`M${x(i)} 9 H${x(i) + gap}`} />{!solid && <path className="tki" d={`M${x(i) + 4} 9 H${x(i) + gap - 4}`} />}</g>
      })}
      {[...states].map((s, i) => (
        <g key={i}>
          <circle className={s} cx={x(i)} cy={9} r={4.2} />
          {s === "r" && <circle className="p" cx={x(i)} cy={9} r={4.2} />}
          {s === "a" && <circle className="pa" cx={x(i)} cy={9} r={4.2} />}
        </g>
      ))}
    </svg>
  )
}
