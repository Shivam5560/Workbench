import { useState } from "react"
import { cleanValues, FieldInputs, initialValues, missingRequired, type FieldJson, type Values } from "../fields/Fields"
import { pickFiles } from "../api"
import { agentName, BUDGET_RAISE_USD, fmtT, usd, type Ask, type RunUI, type Step } from "./reducer"

type Answer = (askId: string, decision: string, note?: string, values?: Values) => unknown

const CopyIcon = () => (
  <svg className="i" viewBox="0 0 16 16" aria-hidden="true"><rect x="5" y="5" width="8.5" height="8.5" rx="1.5" /><path d="M3 10.5V3.8C3 3.3 3.3 3 3.8 3h6.7" /></svg>
)

const FolderIcon = () => (
  <svg className="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M1.8 4.2c0-.6.4-1 1-1h3.4l1.5 1.6h5.5c.6 0 1 .4 1 1v6.9c0 .6-.4 1-1 1H2.8c-.6 0-1-.4-1-1z" /></svg>
)

export const firstAsk = (s: RunUI): Ask | undefined => [...s.pending].sort((a, b) => a.at - b.at)[0]

// Lines added and removed so far, from the tool rows' diff counts.
export const changes = (s: RunUI, step?: string) => s.feed.reduce(([a, d], f) =>
  f.diff && (!step || f.step === step) ? [a + f.diff[0], d + f.diff[1]] : [a, d], [0, 0])

const lower = (t: string) => t.charAt(0).toLowerCase() + t.slice(1)

function Head({ step, kind }: { step: Step; kind: string }) {
  return <div className="askhd"><i className="bullet">{step.no}</i><b>{step.name}</b>· {kind}</div>
}

function Bar({ parts }: { parts: [number, string][] }) {
  return <div className="bar">{parts.map(([w, c], i) => <i key={i} style={{ width: `${Math.min(100, w)}%`, background: c }} />)}</div>
}

function Permission({ ask, step, busy, answer }: { ask: Ask; step: Step; busy: boolean; answer: Answer }) {
  const p = ask.payload, input = p.input ?? {}
  const bash = p.tool === "Bash"
  const literal = String(input.command ?? input.file_path ?? input.path ?? JSON.stringify(input))
  const word = bash ? literal.trim().split(/\s+/)[0] : p.tool
  return (
    <div className="ask">
      <h4>{agentName(step.agent)} wants to {bash ? "run a command" : `use ${p.tool}`}</h4>
      <Head step={step} kind="permission" />
      <div className="cmd">{bash && <span>$</span>}<code>{literal}</code><CopyIcon /></div>
      <p>This project doesn't allow <code>{word}</code> automatically yet, so the agent stopped to ask.</p>
      <div className="acts">
        <button type="button" className="p" disabled={busy} onClick={() => answer(ask.ask_id, "allow_once")}>Allow once</button>
        <div className="acts two">
          <button type="button" disabled={busy} onClick={() => answer(ask.ask_id, "always")}>Always allow {word}</button>
          <button type="button" disabled={busy} onClick={() => answer(ask.ask_id, "deny")}>Don't allow</button>
        </div>
      </div>
      {p.rule && <p className="small">"Always allow" adds <code>{p.rule}</code> to <code>.claude/settings.local.json</code>.</p>}
    </div>
  )
}

function Folder({ ask, step, busy, answer }: { ask: Ask; step: Step; busy: boolean; answer: Answer }) {
  const p = ask.payload, write = !!p.write
  return (
    <div className="ask">
      <h4>{write ? "Wants to change files in another repo" : "Wants to read another repo"}</h4>
      <Head step={step} kind="linked folder" />
      <div className="cmd" style={{ alignItems: "center" }}><FolderIcon />
        <code>{p.path}{p.source && <small>{p.quote ? `${p.source}: "${p.quote}"` : p.source}</small>}</code></div>
      <p>{write ? `${agentName(step.agent)} wants to change files there.`
        : p.tool === "Bash" ? `${agentName(step.agent)} wants to run a command there. You'll see the command before it runs.`
        : "Read only: nothing in that repo will be changed."}</p>
      <div className="acts">
        <button type="button" className="p" disabled={busy} onClick={() => answer(ask.ask_id, "allow_once")}>Allow once</button>
        <div className="acts two">
          <button type="button" disabled={busy} onClick={() => answer(ask.ask_id, "always")}>Always allow</button>
          <button type="button" disabled={busy} onClick={() => answer(ask.ask_id, "deny")}>Don't allow</button>
        </div>
      </div>
      <p className="small">"Always allow" saves it in project settings, under Linked folders.</p>
    </div>
  )
}

function Gate({ ask, step, state, busy, answer }: { ask: Ask; step: Step; state: RunUI; busy: boolean; answer: Answer }) {
  const [note, setNote] = useState("")
  const i = state.steps.indexOf(step), next = state.steps[i + 1]
  const done = state.steps.filter(s => s.status === "done").length, total = state.steps.length
  const [a, d] = changes(state), run = state.run
  const n = note.trim() || undefined
  return (
    <div className="ask">
      <h4>Happy with the work so far?</h4>
      <Head step={step} kind="gate" />
      <div className="facts">
        <div className="fact"><span>Stations</span><Bar parts={[[(done / total) * 100, "var(--line-green)"]]} /><b>{done} of {total}</b></div>
        <div className="fact"><span>Changes</span><Bar parts={a + d ? [[(a / (a + d)) * 100, "var(--diff-add)"], [(d / (a + d)) * 100, "var(--diff-del)"]] : []} /><b className="num">+{a} −{d}</b></div>
        <div className="fact"><span>Cost</span><Bar parts={[[(run.cost_usd / run.budget_usd) * 100, "var(--line)"]]} /><b className="num">{usd(run.cost_usd)}</b></div>
      </div>
      {step.on_send_back && <textarea aria-label="Note for the agent if you send it back" placeholder="Sending it back? Say what to change (optional)"
        value={note} onChange={e => setNote(e.target.value)} />}
      <div className="acts two">
        <button type="button" className="p" disabled={busy} onClick={() => answer(ask.ask_id, "approve", n)}>
          {next ? `Approve and ${lower(next.name)}` : "Approve"}
        </button>
        {step.on_send_back && <button type="button" disabled={busy} onClick={() => answer(ask.ask_id, "send_back", n)}>Send back</button>}
      </div>
    </div>
  )
}

function CheckFailed({ ask, step, busy, answer }: { ask: Ask; step: Step; busy: boolean; answer: Answer }) {
  return (
    <div className="ask">
      <h4>{step.name} failed</h4>
      <Head step={step} kind="check" />
      {step.prompt && <div className="cmd"><span>$</span><code>{step.prompt}</code><CopyIcon /></div>}
      <p>The command did not exit with 0. Open the station to see its output, then retry it or stop the run.</p>
      <div className="acts two">
        <button type="button" className="p" disabled={busy} onClick={() => answer(ask.ask_id, "retry")}>Retry</button>
        <button type="button" disabled={busy} onClick={() => answer(ask.ask_id, "stop")}>Stop the run</button>
      </div>
    </div>
  )
}

function Budget({ ask, step, busy, answer }: { ask: Ask; step: Step; busy: boolean; answer: Answer }) {
  const spent = ask.payload.spent_usd ?? 0, budget = ask.payload.budget_usd ?? 0
  return (
    <div className="ask">
      <h4>The run has used its budget</h4>
      <Head step={step} kind="budget" />
      <div className="facts">
        <div className="fact"><span>Cost</span><Bar parts={[[100, "var(--line)"]]} /><b className="num">{usd(spent)} of {usd(budget)}</b></div>
      </div>
      <p>{step.name} has not started. Allow more to carry on, or stop the run here.</p>
      <div className="acts two">
        <button type="button" className="p" disabled={busy} onClick={() => answer(ask.ask_id, "raise")}>Allow {usd(BUDGET_RAISE_USD)} more</button>
        <button type="button" disabled={busy} onClick={() => answer(ask.ask_id, "stop")}>Stop the run</button>
      </div>
    </div>
  )
}

function InputCard({ ask, step, busy, answer }: { ask: Ask; step: Step; busy: boolean; answer: Answer }) {
  const fields: FieldJson[] = ask.payload.fields ?? []
  const [values, setValues] = useState(() => initialValues(fields, ask.payload.values))
  const missing = missingRequired(fields, values)
  return (
    <div className="ask">
      <h4>{step.name}</h4>
      <Head step={step} kind="input" />
      <FieldInputs fields={fields} values={values} onChange={setValues} pickFiles={pickFiles} idPrefix={ask.ask_id} />
      <div className="acts">
        <button type="button" className="p" disabled={busy || missing.length > 0} onClick={() => answer(ask.ask_id, "submit", undefined, cleanValues(fields, values))}>Submit</button>
      </div>
    </div>
  )
}

type Q = { question: string; header: string; options: { label: string; description?: string | null }[]; multiSelect: boolean }
type Pick = { labels: string[]; other: string }

const answerOf = (q: Q, p: Pick) => {
  const other = p.other.trim()
  return q.multiSelect ? [...q.options.map(o => o.label).filter(l => p.labels.includes(l)), ...(other ? [other] : [])].join(", ")
    : p.labels[0] ?? other
}

function QuestionCard({ ask, step, busy, answer }: { ask: Ask; step: Step; busy: boolean; answer: Answer }) {
  const qs: Q[] = ask.payload.questions ?? []
  const [picks, setPicks] = useState<Pick[]>(() => qs.map(() => ({ labels: [], other: "" })))
  const set = (i: number, f: (p: Pick) => Pick) => setPicks(ps => ps.map((p, j) => (j === i ? f(p) : p)))
  const answers = qs.map((q, i) => answerOf(q, picks[i]))
  const ready = answers.every(Boolean)
  return (
    <div className="ask">
      <h4>{agentName(step.agent)} {qs.length === 1 ? "has a question" : `has ${qs.length} questions`}</h4>
      <Head step={step} kind="question" />
      {qs.map((q, i) => {
        const p = picks[i], kind = q.multiSelect ? "checkbox" : "radio"
        return (
          <fieldset key={i} className="fgroup">
            <legend><span className="chip">{q.header}</span> {q.question}</legend>
            {q.options.map(o => (
              <label key={o.label} className="fopt">
                <input type={kind} name={`${ask.ask_id}-${i}`} checked={p.labels.includes(o.label)}
                  onChange={e => set(i, x => ({ ...x, other: q.multiSelect ? x.other : "",
                    labels: q.multiSelect ? (e.target.checked ? [...x.labels, o.label] : x.labels.filter(l => l !== o.label)) : [o.label] }))} />
                {o.label}{o.description && <small> {o.description}</small>}
              </label>))}
            <label className="fopt">Other
              <input aria-label="Other" value={p.other}
                onChange={e => set(i, x => ({ labels: q.multiSelect ? x.labels : [], other: e.target.value }))} />
            </label>
          </fieldset>)
      })}
      <div className="acts two">
        <button type="button" className="p" disabled={busy || !ready}
          onClick={() => answer(ask.ask_id, "answer", undefined, Object.fromEntries(qs.map((q, i) => [q.question, answers[i]])))}>Submit</button>
        <button type="button" disabled={busy} onClick={() => answer(ask.ask_id, "skip")}>Skip</button>
      </div>
      <p className="small">Skip lets the agent go on with its recommended option.</p>
    </div>
  )
}

const Switch = ({ on }: { on: boolean }) => <i className={"sw2" + (on ? "" : " offs")} />

export function YourTurn({ state, onAnswer }: { state: RunUI; onAnswer: Answer }) {
  const [busy, setBusy] = useState<string | null>(null) // the ask being answered, so a double click sends once
  const ask = firstAsk(state), step = ask && state.steps.find(s => s.id === ask.step_id)
  const answer: Answer = (id, decision, note, values) => {
    setBusy(id)
    Promise.resolve(values === undefined ? onAnswer(id, decision, note) : onAnswer(id, decision, note, values)).catch(() => setBusy(null)) // refused: the card stays usable
  }
  const props = ask && step && { ask, step, state, busy: busy === ask.ask_id, answer }
  if (props) return (
    // key: a new ask gets a fresh card (and an empty note)
    <div className="turn" key={props.ask.ask_id}>
      {props.ask.kind === "permission" ? <Permission {...props} />
        : props.ask.kind === "folder" ? <Folder {...props} />
        : props.ask.kind === "gate" ? <Gate {...props} />
        : props.ask.kind === "input" ? <InputCard {...props} />
        : props.ask.kind === "question" ? <QuestionCard {...props} />
        : props.ask.kind === "check_failed" ? <CheckFailed {...props} />
        : <Budget {...props} />}
    </div>
  )
  return (
    <div className="turn">
      {state.run.status === "done" ? (
        <div className="empty">
          <svg width="120" height="44" viewBox="0 0 120 44" aria-hidden="true"><path d="M6 22 H114" stroke="var(--line)" strokeWidth="8" strokeLinecap="round" /><circle cx="60" cy="22" r="15" fill="var(--line-green)" /><path d="M53 22 l5 5 l9 -10" fill="none" stroke="#fff" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" /></svg>
          <b>End of the line</b>The run is finished. Nothing else needs you.
        </div>
      ) : (
        <div className="empty">
          <svg width="120" height="44" viewBox="0 0 120 44" aria-hidden="true"><path d="M6 22 H114" stroke="var(--line)" strokeWidth="8" strokeLinecap="round" /><path d="M60 22 H114" stroke="var(--panel)" strokeWidth="3.5" strokeLinecap="round" /><circle cx="60" cy="22" r="11" fill="var(--panel)" stroke="var(--line)" strokeWidth="4" /></svg>
          <b>Nothing needs you right now</b>Carry on in your IDE. When an agent needs a decision, this tab's title changes and a card appears here.
          <div className="opts"><span><Switch on />Tab title</span><span><Switch on={false} />Sound</span></div>
        </div>
      )}
    </div>
  )
}

export const waitingFor = (ask: Ask | undefined, now: number) => (ask ? "Waiting " + fmtT(now - ask.at) : "Nothing waiting")
