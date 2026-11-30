import { useState } from "react"

export type FieldKind = "text" | "longtext" | "choice" | "multichoice" | "links" | "files" | "yesno"
export type FieldOption = { label: string; description: string | null }
export type FieldJson = { id: string; label: string; kind: FieldKind; required: boolean; help: string | null; default: unknown; options: FieldOption[] }
export type Values = Record<string, unknown>

const LISTS: FieldKind[] = ["multichoice", "links", "files"]
const empty = (v: unknown) => v === undefined || v === "" || (Array.isArray(v) && v.length === 0)
// a links field keeps its blank rows while typing; they count for nothing
const trimmed = (f: FieldJson, v: unknown) => (f.kind === "links" && Array.isArray(v) ? v.filter(x => String(x).trim()) : v)

export function initialValues(fields: FieldJson[], prior: Values = {}): Values {
  const out: Values = {}
  for (const f of fields) {
    const fallback = f.kind === "yesno" ? false : LISTS.includes(f.kind) ? [] : ""
    out[f.id] = prior[f.id] ?? f.default ?? fallback
  }
  return out
}

export const missingRequired = (fields: FieldJson[], values: Values): string[] =>
  fields.filter(f => f.required && empty(trimmed(f, values[f.id]))).map(f => f.label)

export function cleanValues(fields: FieldJson[], values: Values): Values {
  const out: Values = {}
  for (const f of fields) {
    const v = trimmed(f, values[f.id])
    if (f.kind === "yesno" || !empty(v)) out[f.id] = v
  }
  return out
}

type Props = {
  fields: FieldJson[]; values: Values; onChange: (v: Values) => void
  pickFiles: () => Promise<string[]>; idPrefix: string
  errors?: Record<string, string> // field id -> message, shown under the control
}

export function FieldInputs({ fields, values, onChange, pickFiles, idPrefix, errors = {} }: Props) {
  const [pickErr, setPickErr] = useState<Record<string, string>>({})
  const set = (id: string, v: unknown) => onChange({ ...values, [id]: v })
  const list = (id: string) => (Array.isArray(values[id]) ? (values[id] as string[]) : [])

  const choose = async (id: string) => {
    setPickErr(p => ({ ...p, [id]: "" }))
    try { set(id, [...list(id), ...(await pickFiles()).filter(p => !list(id).includes(p))]) }
    catch (e: any) { setPickErr(p => ({ ...p, [id]: String(e.message ?? e) })) }
  }

  return <>{fields.map(f => {
    const id = `${idPrefix}-${f.id}`
    const req = f.required ? { "aria-required": true as const } : {}
    const label = `${f.label}${f.required ? " *" : ""}`
    const err = errors[f.id] || pickErr[f.id]
    let control
    if (f.kind === "text") control = <input id={id} {...req} value={String(values[f.id] ?? "")} placeholder={f.help ?? undefined} onChange={e => set(f.id, e.target.value)} />
    else if (f.kind === "longtext") control = <textarea id={id} {...req} rows={4} value={String(values[f.id] ?? "")} placeholder={f.help ?? undefined} onChange={e => set(f.id, e.target.value)} />
    else if (f.kind === "choice") control = (
      <select id={id} {...req} value={String(values[f.id] ?? "")} onChange={e => set(f.id, e.target.value)}>
        <option value="">{f.required ? "Choose one" : "None"}</option>
        {f.options.map(o => <option key={o.label} value={o.label}>{o.label}</option>)}
      </select>)
    else if (f.kind === "yesno") control = <input id={id} type="checkbox" {...req} checked={values[f.id] === true} onChange={e => set(f.id, e.target.checked)} />
    else if (f.kind === "multichoice") control = (
      <div role="group" aria-labelledby={`${id}-l`} {...req} className="fgroup">
        {f.options.map(o => (
          <label key={o.label} className="fopt">
            <input type="checkbox" checked={list(f.id).includes(o.label)}
              onChange={e => set(f.id, e.target.checked ? [...list(f.id), o.label] : list(f.id).filter(x => x !== o.label))} />
            {o.label}{o.description && <small> {o.description}</small>}
          </label>))}
      </div>)
    else if (f.kind === "links") control = (
      <div role="group" aria-labelledby={`${id}-l`} {...req} className="fgroup">
        {list(f.id).map((u, i) => (
          <div key={i} className="frow">
            <input aria-label={`${f.label} ${i + 1}`} value={u} placeholder={f.help ?? undefined}
              onChange={e => set(f.id, list(f.id).map((x, j) => (j === i ? e.target.value : x)))} />
            <button type="button" className="gbtn" aria-label={`Remove ${f.label} ${i + 1}`} onClick={() => set(f.id, list(f.id).filter((_, j) => j !== i))}>Remove</button>
          </div>))}
        <div><button type="button" className="gbtn" onClick={() => set(f.id, [...list(f.id), ""])}>Add</button></div>
      </div>)
    else control = (
      <div role="group" aria-labelledby={`${id}-l`} {...req} className="fgroup">
        {list(f.id).map(p => (
          <div key={p} className="frow">
            <span className="mono">{p}</span>
            <button type="button" className="gbtn" aria-label={`Remove ${p}`} onClick={() => set(f.id, list(f.id).filter(x => x !== p))}>Remove</button>
          </div>))}
        <div><button type="button" className="gbtn" onClick={() => choose(f.id)}>Choose files</button></div>
      </div>)
    const simple = f.kind === "text" || f.kind === "longtext" || f.kind === "choice" || f.kind === "yesno"
    return (
      <div className="fld" key={f.id}>
        {simple ? <label htmlFor={id}>{label}</label> : <span id={`${id}-l`} className="flabel">{label}</span>}
        {control}
        {err && <small role="alert" className="ferr">{err}</small>}
      </div>)
  })}</>
}
