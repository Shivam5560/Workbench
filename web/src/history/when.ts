// Times are epoch seconds, shown on the 24-hour clock in the local time zone.
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
const p2 = (n: number) => String(n).padStart(2, "0")
const midnight = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
const daysBetween = (ts: number, now: number) => Math.round((midnight(new Date(now * 1000)) - midnight(new Date(ts * 1000))) / 864e5)

export const hhmm = (ts: number) => { const d = new Date(ts * 1000); return `${p2(d.getHours())}:${p2(d.getMinutes())}` }

export function dayWord(ts: number, now: number): string {
  const n = daysBetween(ts, now), d = new Date(ts * 1000)
  return n <= 0 ? "today" : n === 1 ? "yesterday" : n <= 6 ? DAYS[d.getDay()] : `${d.getDate()} ${MONTHS[d.getMonth()]}`
}

export function when(ts: number, now: number): string {
  const w = dayWord(ts, now), n = daysBetween(ts, now)
  const day = w === "today" ? "Today" : w === "yesterday" ? "Yesterday" : n <= 6 ? w.slice(0, 3) : w
  return `${day} ${hhmm(ts)}`
}

export function ago(ts: number, now: number): string {
  const s = now - ts
  if (s < 60) return "just now"
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  const n = daysBetween(ts, now)
  return n <= 1 ? "yesterday" : `${n} days ago`
}

export function fmtBytes(n: number): string {
  const kb = n / 1024
  if (kb < 1024) return `${Math.round(kb)} KB`
  const mb = kb / 1024
  return mb < 10 ? `${mb.toFixed(1)} MB` : `${Math.round(mb)} MB`
}
