// Push alerts: Slack, Google Chat or any webhook, told when a run needs a person or ends. Saved on this computer.
import { useEffect, useState, type FormEvent } from "react"
import { getHooks, putHooks, testHook, type Hook, type HookKind } from "../api"

const msg = (e: any) => String(e?.message ?? e)
export const EVENT_LABEL: Record<string, string> = {
  question: "Agent question", permission: "Permission", folder: "Linked folder", input: "Input needed",
  gate: "Gate ready", check_failed: "Check failed", budget: "Budget used", review: "Review asked",
  handoff: "Hand-off", returned: "Hand-off back", done: "Run done", failed: "Run failed",
}
const KIND_LABEL: Record<HookKind, string> = { slack: "Slack", gchat: "Google Chat", generic: "Other (JSON)" }
const blank = { name: "", kind: "slack" as HookKind, url: "" }
const shortUrl = (u: string) => { try { const x = new URL(u); return `${x.host}/…` } catch { return "…" } }

export function Alerts({ projectKey }: { projectKey: string }) {
  const [hooks, setHooks] = useState<Hook[] | null>(null)
  const [events, setEvents] = useState<string[]>([])
  const [defaults, setDefaults] = useState<string[]>([])
  const [draft, setDraft] = useState<typeof blank | null>(null)
  const [tests, setTests] = useState<Record<string, string>>({})
  const [error, setError] = useState("")
  useEffect(() => {
    getHooks(projectKey).then(r => { setHooks(r.hooks); setEvents(r.events); setDefaults(r.default_events) }, e => setError(msg(e)))
  }, [projectKey])

  const save = (next: Hook[], after?: () => void) => {
    setError("")
    putHooks(projectKey, next).then(r => { setHooks(r.hooks); after?.() }, e => setError(msg(e)))
  }
  const toggle = (h: Hook, ev: string) =>
    save(hooks!.map(x => (x.name === h.name ? { ...x, events: x.events.includes(ev) ? x.events.filter(e => e !== ev) : [...x.events, ev] } : x)))
  const test = (name: string) => {
    setTests(t => ({ ...t, [name]: "Sending…" }))
    testHook(projectKey, name).then(r => setTests(t => ({ ...t, [name]: r.ok ? "Sent. Check the channel." : r.error })),
      e => setTests(t => ({ ...t, [name]: msg(e) })))
  }
  const add = (e: FormEvent) => {
    e.preventDefault()
    if (!draft || !hooks) return
    const h = { ...draft, name: draft.name.trim(), url: draft.url.trim(), events: defaults }
    save([...hooks, h], () => { setDraft(null); test(h.name) })
  }

  return (
    <section className="scard" aria-labelledby="st-alerts">
      <h3 id="st-alerts">Push alerts</h3>
      <p>Post to a chat channel when a run needs someone: a question, an input, a gate, a review or a hand-off. Pick the events per webhook. Saved on this computer only, because a webhook URL is a secret.</p>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="links">
        {hooks?.map(h => (
          <div key={h.name} className="link hook">
            <span className="ic" aria-hidden="true"><i className="dot ok" /></span>
            <div>
              <b>{h.name}</b><small className="mono">{KIND_LABEL[h.kind]} · {shortUrl(h.url)}</small>
              <div className="evs" role="group" aria-label={`Events sent to ${h.name}`}>
                {events.map(ev => (
                  <button key={ev} type="button" className="ev" aria-pressed={h.events.includes(ev)} onClick={() => toggle(h, ev)}>{EVENT_LABEL[ev] ?? ev}</button>
                ))}
              </div>
              {tests[h.name] && <small role="status">{tests[h.name]}</small>}
            </div>
            <span className="acts">
              <button type="button" className="gbtn" onClick={() => test(h.name)}>Test</button>
              <button type="button" className="gbtn" aria-label={`Remove ${h.name}`} onClick={() => save(hooks.filter(x => x.name !== h.name))}>Remove</button>
            </span>
          </div>
        ))}
        {hooks && !hooks.length && <p className="small">No webhooks yet. Alerts show only in this browser.</p>}
        {draft === null
          ? <button type="button" className="add" onClick={() => setDraft(blank)}>Add a webhook…</button>
          : <form className="mform" onSubmit={add}>
              <label className="mfield">Name
                <input className="mono" autoFocus value={draft.name} placeholder="team-reviews" onChange={e => setDraft({ ...draft, name: e.target.value })} /></label>
              <label className="mfield">Kind
                <select value={draft.kind} onChange={e => setDraft({ ...draft, kind: e.target.value as HookKind })}>
                  {(Object.keys(KIND_LABEL) as HookKind[]).map(k => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
                </select></label>
              <label className="mfield">Webhook URL
                <input className="mono" value={draft.url} placeholder={draft.kind === "gchat" ? "https://chat.googleapis.com/v1/spaces/…" : "https://hooks.slack.com/services/…"}
                  onChange={e => setDraft({ ...draft, url: e.target.value })} /></label>
              <div className="acts">
                <button className="gbtn p" type="submit" disabled={!draft.name.trim() || !draft.url.trim()}>Add and send a test</button>
                <button className="gbtn" type="button" onClick={() => setDraft(null)}>Cancel</button>
              </div>
            </form>}
      </div>
      <p className="small" style={{ marginTop: 12 }}>Slack: an incoming webhook from your Slack app. Google Chat: a space's webhook (Apps &amp; integrations). Other: a POST with JSON <code>{"{text, event, project, run, title, step}"}</code>.</p>
    </section>
  )
}
