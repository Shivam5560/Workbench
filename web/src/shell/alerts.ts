import type { RunSummary } from "../api"

type Ask = NonNullable<RunSummary["ask"]>

export function askAlert(a: Ask): { title: string; sub: string } {
  const name = a.name ?? "A station"
  switch (a.kind) {
    case "permission":
      return { title: `${name} needs you`, sub: !a.tool || a.tool === "Bash" ? "Asking to run a command" : `Asking to use ${a.tool}` }
    case "folder": return { title: `${name} needs you`, sub: a.write ? "Wants to change files in a linked folder" : "Wants to read a linked folder" }
    case "gate": return { title: `Ready for your ${name.toLowerCase()}`, sub: "Waiting for your decision" }
    case "question": return { title: `${name} needs you`, sub: "Asking you a question" }
    case "input": return { title: `${name} needs you`, sub: "Waiting for your input" }
    case "check_failed": return { title: `${name} failed`, sub: "Retry it or stop the run" }
    default: return { title: "The run has used its budget", sub: "Allow $5.00 more or stop it" }
  }
}

const KEY = "workbench.alerts" // "off" means muted; on by default
export function alertsOn(): boolean {
  try { return localStorage.getItem(KEY) !== "off" } catch { return true }
}
export function setAlertsOn(on: boolean) {
  try { localStorage.setItem(KEY, on ? "on" : "off") } catch { /* private mode: the choice just doesn't persist */ }
}

// Browsers only show notifications after a permission; ask once, from a click, while alerts are on.
export function askNotifyPermission(): boolean {
  if (typeof Notification === "undefined" || Notification.permission !== "default") return false
  void Notification.requestPermission()
  return true
}

export function beep() {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (!Ctx) return
    const ctx = new Ctx(), gain = ctx.createGain()
    gain.gain.value = 0.08
    gain.connect(ctx.destination)
    for (const [hz, at, len] of [[880, 0, 0.12], [660, 0.12, 0.16]]) {
      const o = ctx.createOscillator()
      o.type = "sine"; o.frequency.value = hz
      o.connect(gain); o.start(ctx.currentTime + at); o.stop(ctx.currentTime + at + len)
    }
    setTimeout(() => ctx.close(), 600)
  } catch { /* no sound is fine */ }
}

export function notify(title: string, body: string, tag: string) {
  try {
    if (typeof Notification !== "undefined" && Notification.permission === "granted") new Notification(title, { body, tag })
  } catch { /* some browsers refuse the constructor */ }
}
