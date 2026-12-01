import { agentName, fmtT, stepSecs, usd, type AskKind, type Step } from "./reducer"

const KIND = { agent: "Agent step", gate: "Gate", check: "Check", action: "Action", input: "Input step" }
const STATE = { done: "Done", run: "Working", ask: "Waiting for you", wait: "Not started", failed: "Failed" }

// The hover card over a station (prototype showTip). position: fixed, so the map's scroller never clips it.
export function StationCard({ step: s, el, now, asking }: { step: Step; el: Element; now: number; asking?: AskKind }) {
  const r = (el.querySelector(".c") ?? el).getBoundingClientRect()
  const left = Math.max(8, Math.min(r.left + r.width / 2 - 122, window.innerWidth - 252))
  const secs = stepSecs(s, now)
  return (
    <div className="tip" role="tooltip" style={{ left, top: r.bottom + 12 }}>
      <h6><i className="bullet" style={{ ["--c" as string]: s.status === "ask" ? "var(--signal-red)" : "var(--line)" }}>{s.no}</i>{s.name}</h6>
      <p>{s.status === "ask" && asking === "question" ? "Asking you a question" : STATE[s.status]}</p>
      <dl>
        <dt>Kind</dt><dd>{KIND[s.type]}</dd>
        {(s.type === "agent" || s.type === "action") && <><dt>Agent</dt><dd>{agentName(s.agent)}</dd>{s.model && <><dt>Model</dt><dd>{s.model}</dd></>}{s.effort && <><dt>Effort</dt><dd>{s.effort}</dd></>}</>}
        {s.carried ? <>
          <dt>Ran in</dt><dd>Run {s.carried_from}</dd>
          <dt>Time</dt><dd>{s.carried.secs ? fmtT(s.carried.secs) : "–"}</dd>
          <dt>Cost</dt><dd>{s.carried.usd ? usd(s.carried.usd) : "–"}</dd>
          <dt>Tokens</dt><dd>{s.carried.tokens ? (s.carried.tokens / 1000).toFixed(1) + "k" : "–"}</dd>
        </> : <>
          <dt>Time</dt><dd>{secs ? fmtT(secs) : "–"}</dd>
          <dt>Cost</dt><dd>{s.cost ? usd(s.cost) : "–"}</dd>
          <dt>Tokens</dt><dd>{s.tokens ? (s.tokens / 1000).toFixed(1) + "k" : "–"}</dd>
        </>}
      </dl>
      <p className="hintl">Click to open this step</p>
    </div>
  )
}
