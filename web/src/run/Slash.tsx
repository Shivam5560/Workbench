// A textarea that offers the agent's commands and skills after `/` (or `$` for Codex), as Claude Code's own prompt does.
// The list comes from /api/commands once per box; arrows move, Enter or Tab inserts, Esc closes.
import { useEffect, useRef, useState, type KeyboardEvent, type TextareaHTMLAttributes } from "react"
import { api } from "../api"

export type Cmd = { name: string; description: string; hint: string; insert: string }
const lists = new Map<string, Promise<Cmd[]>>() // one request per project, agent and level for the page's life

export function loadCommands(project: string, agent: string, context: string): Promise<Cmd[]> {
  const k = `${project}\n${agent}\n${context}`
  if (!lists.has(k)) {
    const q = new URLSearchParams({ project, agent, context })
    lists.set(k, api<{ commands: Cmd[] }>(`/api/commands?${q}`).then(r => r.commands ?? []).catch(() => { lists.delete(k); return [] }))
  }
  return lists.get(k)!
}

/** The `/word` (or `$word`) being typed at the caret, at the start of the text or after a space or newline. */
export function slashAt(text: string, caret: number): { start: number; query: string } | null {
  const m = /(^|\s)([/$])([\w:.-]*)$/.exec(text.slice(0, caret))
  return m ? { start: caret - m[3].length - 1, query: m[3].toLowerCase() } : null
}

type Props = Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "onChange" | "value"> & {
  value: string; onChange: (v: string) => void; project?: string; agent?: string | null; context?: string | null
}

export function SlashText({ value, onChange, project, agent, context, onKeyDown, ...rest }: Props) {
  const box = useRef<HTMLTextAreaElement>(null)
  const [all, setAll] = useState<Cmd[] | null>(null)
  const [at, setAt] = useState<{ start: number; query: string } | null>(null)
  const [pick, setPick] = useState(0)
  const who = agent || "claude-code"
  useEffect(() => { setAll(null) }, [project, who, context])
  const sigil = who === "codex" ? "$" : "/"
  const shown = at && all ? all.filter(c => c.name.toLowerCase().includes(at.query))
    .sort((a, b) => +!a.name.toLowerCase().startsWith(at.query) - +!b.name.toLowerCase().startsWith(at.query)).slice(0, 50) : []
  const open = !!at && shown.length > 0
  useEffect(() => { if (open) document.getElementById(`slash-${pick}`)?.scrollIntoView?.({ block: "nearest" }) }, [open, pick])

  const look = (text: string, caret: number) => {
    const found = project ? slashAt(text, caret) : null
    const ok = found && text[found.start] === sigil ? found : null
    setAt(ok)
    setPick(0)
    if (ok && all === null && project) loadCommands(project, who, context || "full").then(setAll)
  }
  const choose = (c: Cmd) => {
    if (!at) return
    const caret = box.current?.selectionStart ?? value.length
    const next = value.slice(0, at.start) + c.insert + value.slice(caret)
    onChange(next)
    setAt(null)
    const pos = at.start + c.insert.length
    requestAnimationFrame(() => { box.current?.focus(); box.current?.setSelectionRange(pos, pos) })
  }
  const key = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (open) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault()
        setPick(p => (p + (e.key === "ArrowDown" ? 1 : -1) + shown.length) % shown.length)
        return
      }
      if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); choose(shown[pick]); return }
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setAt(null); return }
    }
    onKeyDown?.(e)
  }
  return (
    <div className="slash">
      <textarea {...rest} ref={box} value={value} onKeyDown={key} role={open ? "combobox" : undefined} aria-expanded={open ? true : undefined}
        aria-autocomplete={project ? "list" : undefined} aria-controls={open ? "slash-list" : undefined}
        aria-activedescendant={open ? `slash-${pick}` : undefined}
        onChange={e => { onChange(e.target.value); look(e.target.value, e.target.selectionStart) }}
        onClick={e => look(value, e.currentTarget.selectionStart)} onBlur={() => setTimeout(() => setAt(null), 120)} />
      {open && (
        <ul className="slash-list" id="slash-list" role="listbox" aria-label="Commands">
          {shown.map((c, i) => (
            <li key={c.name} id={`slash-${i}`} role="option" aria-selected={i === pick}
              onMouseDown={e => { e.preventDefault(); choose(c) }} onMouseEnter={() => setPick(i)}>
              <b>{sigil}{c.name}</b>{c.hint && <code>{c.hint}</code>}<span>{c.description}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
