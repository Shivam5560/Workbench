// This computer's machines: where a check station can run besides here.
import { useEffect, useState, type FormEvent } from "react"
import { deleteMachine, getMachines, putMachine, testMachine, type Machine, type MachineTest } from "../api"

const msg = (e: any) => String(e?.message ?? e)
const blank = { name: "", host: "", folder: "" }

export function Machines() {
  const [list, setList] = useState<Machine[] | null>(null)
  const [draft, setDraft] = useState<typeof blank | null>(null) // the Add a machine form; null = closed
  const [tests, setTests] = useState<Record<string, MachineTest | "testing">>({})
  const [error, setError] = useState("")
  useEffect(() => { getMachines().then(setList, e => setError(msg(e))) }, [])

  const test = (name: string) => {
    setTests(t => ({ ...t, [name]: "testing" }))
    testMachine(name).then(r => setTests(t => ({ ...t, [name]: r })),
      e => setTests(t => ({ ...t, [name]: { ok: false, system: "", folder: "", error: msg(e) } })))
  }
  const add = (e: FormEvent) => {
    e.preventDefault()
    if (!draft) return
    const name = draft.name.trim()
    setError("")
    putMachine(name, draft.host, draft.folder).then(l => { setList(l); setDraft(null); test(name) }, err => setError(msg(err)))
  }
  const field = (k: keyof typeof blank, label: string, placeholder: string) => (
    <label className="mfield">{label}
      <input className="mono" value={draft![k]} placeholder={placeholder} autoFocus={k === "name"}
        onChange={e => setDraft({ ...draft!, [k]: e.target.value })} /></label>
  )

  return (
    <section className="scard" aria-labelledby="st-machines">
      <h3 id="st-machines">Machines</h3>
      <p>Other computers a check station can run on, over SSH, for example to verify a build on Linux. Workbench copies the run's files there and runs the command. This list is saved on this computer and is shared by all your projects.</p>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="links">
        {list?.map(m => {
          const t = tests[m.name]
          return (
            <div key={m.name} className="link machine">
              <span className="ic" aria-hidden="true"><i className={"dot" + (t && t !== "testing" ? (t.ok ? " ok" : " no") : "")} /></span>
              <div><b>{m.name}</b><small className="mono">{m.host} · {m.folder}</small>
                <small role="status">{t === "testing" ? "Testing…" : !t ? "" : t.ok ? `Ready: ${t.system}, folder ${t.folder}` : t.error}</small></div>
              <span className="acts">
                <button type="button" className="gbtn" disabled={t === "testing"} onClick={() => test(m.name)}>Test</button>
                <button type="button" className="gbtn" aria-label={`Remove ${m.name}`}
                  onClick={() => deleteMachine(m.name).then(setList, e => setError(msg(e)))}>Remove</button>
              </span>
            </div>
          )
        })}
        {list && !list.length && <p className="small">No machines yet. Every station runs on this computer.</p>}
        {draft === null
          ? <button type="button" className="add" onClick={() => setDraft(blank)}>Add a machine…</button>
          : <form className="mform" onSubmit={add}>
              {field("name", "Name", "linux-ci")}
              {field("host", "SSH destination", "user@host or an ssh config alias")}
              {field("folder", "Folder there (optional)", ".workbench/work")}
              <div className="acts">
                <button className="gbtn p" type="submit" disabled={!draft.name.trim() || !draft.host.trim()}>Add and test</button>
                <button className="gbtn" type="button" onClick={() => setDraft(null)}>Cancel</button>
              </div>
            </form>}
      </div>
      <p className="small" style={{ marginTop: 12 }}>Sign-in uses your own SSH keys and config; connect once in a terminal first so the machine's key is known. Workbench stores no password. The machine needs <code>sh</code> and <code>tar</code> (Linux or macOS). Secret files such as <code>.env</code> are never copied.</p>
    </section>
  )
}
