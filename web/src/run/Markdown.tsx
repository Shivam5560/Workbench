import type { ReactNode } from "react"

// The markdown agents write in their replies: headings, lists, tables, quotes, code, bold, italic and links.
// Built as React elements, never HTML, so text from an agent can't inject markup.
// ponytail: one level of lists (deeper items keep their indent), no images or HTML; add a library if agents need more.

const INLINE = /(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|\[[^\]\n]+\]\([^)\s]+\)|(?<![\w*])\*[^*\s][^*\n]*\*(?!\w)|(?<!\w)_[^_\s][^_\n]*_(?!\w))/g

export function inline(text: string): ReactNode[] {
  return text.split(INLINE).map((p, i) => {
    if (i % 2 === 0) return p
    if (p.startsWith("`")) return <code key={i}>{p.slice(1, -1)}</code>
    if (p.startsWith("**") || p.startsWith("__")) return <strong key={i}>{inline(p.slice(2, -2))}</strong>
    if (p.startsWith("[")) {
      const m = p.match(/^\[([^\]]+)\]\(([^)]+)\)$/)!
      return /^https?:\/\//.test(m[2]) ? <a key={i} href={m[2]} target="_blank" rel="noopener noreferrer">{m[1]}</a> : m[1]
    }
    return <em key={i}>{inline(p.slice(1, -1))}</em>
  })
}

const cells = (row: string) => row.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim())
const isRule = (l: string) => /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(l) && l.includes("|")
const LIST = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/

export function Markdown({ text }: { text: string }) {
  const lines = text.replace(/\r\n/g, "\n").split("\n")
  const out: ReactNode[] = []
  let i = 0
  while (i < lines.length) {
    const l = lines[i], k = out.length
    if (!l.trim()) { i++; continue }
    if (l.startsWith("```")) { // fenced code
      const body: string[] = []
      for (i++; i < lines.length && !lines[i].startsWith("```"); i++) body.push(lines[i])
      i++
      out.push(<pre key={k} className="tx-code">{body.join("\n")}</pre>)
      continue
    }
    const h = l.match(/^(#{1,6})\s+(.*)$/)
    if (h) { const H = `h${Math.min(6, h[1].length + 2)}` as "h3"; out.push(<H key={k} className="md-h">{inline(h[2])}</H>); i++; continue }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)) { out.push(<hr key={k} />); i++; continue }
    if (l.includes("|") && i + 1 < lines.length && isRule(lines[i + 1])) { // table
      const head = cells(l), rows: string[][] = []
      for (i += 2; i < lines.length && lines[i].includes("|") && lines[i].trim(); i++) rows.push(cells(lines[i]))
      out.push(<div key={k} className="md-table"><table><thead><tr>{head.map((c, j) => <th key={j}>{inline(c)}</th>)}</tr></thead>
        <tbody>{rows.map((r, n) => <tr key={n}>{head.map((_, j) => <td key={j}>{inline(r[j] ?? "")}</td>)}</tr>)}</tbody></table></div>)
      continue
    }
    if (l.startsWith(">")) {
      const body: string[] = []
      for (; i < lines.length && lines[i].startsWith(">"); i++) body.push(lines[i].replace(/^>\s?/, ""))
      out.push(<blockquote key={k}><Markdown text={body.join("\n")} /></blockquote>)
      continue
    }
    const first = l.match(LIST)
    if (first) {
      const ordered = /\d/.test(first[2]), items: { indent: number; text: string }[] = []
      for (; i < lines.length; i++) {
        const m = lines[i].match(LIST)
        if (m) items.push({ indent: m[1].length, text: m[3] })
        else if (lines[i].trim() && /^\s+/.test(lines[i]) && items.length) items[items.length - 1].text += " " + lines[i].trim()
        else break
      }
      const L = ordered ? "ol" : "ul"
      out.push(<L key={k} className="md-list">{items.map((it, n) =>
        <li key={n} style={it.indent ? { marginLeft: Math.min(it.indent, 8) * 8 } : undefined}>{inline(it.text)}</li>)}</L>)
      continue
    }
    const para: string[] = []
    for (; i < lines.length && lines[i].trim() && !/^(```|#{1,6}\s|>)/.test(lines[i]) && !LIST.test(lines[i])
      && !(lines[i].includes("|") && isRule(lines[i + 1] ?? "")); i++) para.push(lines[i])
    if (!para.length) para.push(lines[i++]) // never stall on a line no rule above took
    out.push(<p key={k} className="md-p">{para.flatMap((p, n) => (n ? [<br key={"b" + n} />, ...inline(p)] : inline(p)))}</p>)
  }
  return <>{out}</>
}
