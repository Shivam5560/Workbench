// The prototype's YAML panel (drawYAML + flashSel): numbered, coloured lines; the selected station's lines highlighted.
import { useEffect, useRef, type ReactNode } from "react"
import "./editor.css"

export type YamlLine = { text: string; key: string | null }
type Props = {
  path: string
  lines: YamlLine[]
  selectedKey: string | null
  badLine: number | null // 1-based, from the server
  flash: { key: string; n: number } | null // n changes on every edit, so the same station flashes again
}

// Colour one line the way the prototype does: keys, values, the `type`/`default` words, the agent comment.
function colour(text: string): ReactNode {
  if (text.startsWith("#")) return <span className="c">{text}</span>
  const m = /^(\s*(?:- )?)([a-z_]+):(.*)$/.exec(text)
  if (!m) return text
  const [, ind, k, rest] = m
  let val = rest, note = ""
  const at = rest.indexOf("   # ")
  if (!ind && k === "agent" && at >= 0) [val, note] = [rest.slice(0, at), rest.slice(at)]
  const lead = val.length - val.trimStart().length // keep the text exact: textContent is the line
  const cls = k === "type" || k === "default" ? "t" : "v"
  return <>{ind}<span className="k">{k}</span>:{val.slice(0, lead)}{val.trim() && <span className={cls}>{val.slice(lead)}</span>}
    {note && <span className="c">{note}</span>}</>
}

export function YamlPane({ path, lines, selectedKey, badLine, flash }: Props) {
  const pre = useRef<HTMLPreElement>(null)
  useEffect(() => {
    if (!flash || !pre.current) return
    const ls = [...pre.current.querySelectorAll<HTMLElement>(`[data-key="${flash.key}"]`)]
    ls.forEach((l) => { l.classList.remove("flash"); void l.offsetWidth; l.classList.add("flash") })
    if (ls[0]) pre.current.scrollTop = Math.max(0, ls[0].offsetTop - 60)
  }, [flash])
  useEffect(() => {
    const l = badLine ? (pre.current?.children[badLine - 1] as HTMLElement | undefined) : undefined
    if (l) pre.current!.scrollTop = Math.max(0, l.offsetTop - 60)
  }, [badLine])
  return (
    <section className="panel yamlcard" aria-label="Generated YAML">
      <div className="phead"><h3>YAML</h3><small>{path}</small><span className="live"><span>Written as you edit</span></span></div>
      <pre className="yaml" ref={pre}>
        {lines.map((l, i) => (
          <span key={i} data-key={l.key ?? undefined}
            className={"l" + (l.key && l.key === selectedKey ? " hl" : "") + (i + 1 === badLine ? " bad" : "")}>{colour(l.text)}</span>
        ))}
      </pre>
    </section>
  )
}
