// Edits a list of input fields: the pipeline's Run inputs, or the fields of one input step.
import { useState } from "react"
import type { FieldJson, FieldKind, FieldOption } from "../fields/Fields"

const KINDS: [FieldKind, string][] = [["text", "Text"], ["longtext", "Long text"], ["choice", "Choice"], ["multichoice", "Multiple choice"], ["links", "Links"], ["files", "Files"], ["yesno", "Yes / no"]]
const CHOICE: FieldKind[] = ["choice", "multichoice"]
const labelsOf = (o: FieldOption[]) => o.map((x) => x.label)

// One label per line; a label that is unchanged keeps its description.
function Options({ id, options, onChange }: { id: string; options: FieldOption[]; onChange: (o: FieldOption[]) => void }) {
  const parse = (t: string) => t.split("\n").map((l) => l.trim()).filter(Boolean)
  const [text, setText] = useState(labelsOf(options).join("\n"))
  const shown = parse(text).join("\n") === labelsOf(options).join("\n") ? text : labelsOf(options).join("\n") // follows moves and resets
  return (
    <div className="fld"><label htmlFor={id}>Options, one per line (the first is recommended)</label>
      <textarea id={id} value={shown} onChange={(e) => {
        setText(e.target.value)
        onChange(parse(e.target.value).map((l) => options.find((o) => o.label === l) ?? { label: l, description: null }))
      }} /></div>
  )
}

type Props = { fields: FieldJson[]; onChange: (f: FieldJson[]) => void; taken: Set<string>; idPrefix: string }

export function FieldsEditor({ fields, onChange, taken, idPrefix }: Props) {
  const put = (i: number, patch: Partial<FieldJson>) => onChange(fields.map((f, j) => (j === i ? { ...f, ...patch } : f)))
  const move = (i: number, d: number) => {
    const next = [...fields];
    [next[i], next[i + d]] = [next[i + d], next[i]]
    onChange(next)
  }
  const add = () => {
    const used = new Set([...taken, ...fields.map((f) => f.id)])
    let id = "field"
    for (let n = 2; used.has(id); n++) id = `field-${n}`
    onChange([...fields, { id, label: "New field", kind: "text", required: false, help: null, default: null, options: [] }])
  }
  const setKind = (i: number, kind: FieldKind) =>
    put(i, { kind, default: null, options: CHOICE.includes(kind) ? (fields[i].options.length ? fields[i].options : [{ label: "Option 1", description: null }, { label: "Option 2", description: null }]) : [] })
  const setOptions = (i: number, options: FieldOption[]) => {
    const d = fields[i].default, ok = (x: unknown) => options.some((o) => o.label === x)
    put(i, { options, default: Array.isArray(d) ? d.filter(ok) : ok(d) ? d : null })
  }
  return (
    <div className="fieldlist">
      {fields.map((f, i) => {
        const p = `${idPrefix}-${i}`
        const dup = taken.has(f.id) || fields.some((o, j) => j !== i && o.id === f.id)
        return (
          <fieldset key={i} className="fieldbox">
            <legend>{f.label || f.id}</legend>
            <div className="fld"><label htmlFor={`${p}-id`}>Id</label>
              <input id={`${p}-id`} className="mono" value={f.id} aria-invalid={dup} onChange={(e) => put(i, { id: e.target.value })} />
              {dup && <span className="lb" role="alert">This id is used by another field.</span>}</div>
            <div className="fld"><label htmlFor={`${p}-label`}>Label</label>
              <input id={`${p}-label`} value={f.label} onChange={(e) => put(i, { label: e.target.value })} /></div>
            <div className="fld"><label htmlFor={`${p}-kind`}>Kind</label>
              <select id={`${p}-kind`} value={f.kind} onChange={(e) => setKind(i, e.target.value as FieldKind)}>
                {KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
            <label className="check"><input type="checkbox" checked={f.required} onChange={(e) => put(i, { required: e.target.checked })} /><span>Required</span></label>
            <div className="fld"><label htmlFor={`${p}-help`}>Help</label>
              <input id={`${p}-help`} value={f.help ?? ""} onChange={(e) => put(i, { help: e.target.value || null })} /></div>
            {CHOICE.includes(f.kind) && <Options id={`${p}-options`} options={f.options} onChange={(o) => setOptions(i, o)} />}
            <div className="fieldact">
              <button type="button" className="danger" disabled={i === 0} onClick={() => move(i, -1)}>Move up</button>
              <button type="button" className="danger" disabled={i === fields.length - 1} onClick={() => move(i, 1)}>Move down</button>
              <button type="button" className="danger" onClick={() => onChange(fields.filter((_, j) => j !== i))}>Remove field</button>
            </div>
          </fieldset>
        )
      })}
      <button type="button" className="danger" onClick={add}>Add field</button>
    </div>
  )
}
