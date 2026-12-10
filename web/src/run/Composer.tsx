import { useState, type FormEvent, type KeyboardEvent } from "react"
import { agentName, ENDED, type RunUI, type Step } from "./reducer"
import { SlashText } from "./Slash"

export const SendIcon = () => (
  <svg className="i" style={{ width: 14, height: 14 }} viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 8h10M9 4.5L12.5 8 9 11.5" /></svg>
)

// Enter sends, Shift+Enter is a new line. Shared by the run composer and the step panel.
export function MessageBox({ enabled, placeholder, hint, label, onSend, children, project, agent, context }: {
  enabled: boolean; placeholder: string; hint: string; label: string; onSend: (text: string) => void
  children?: React.ReactNode; project?: string; agent?: string | null; context?: string | null // for the `/` list
}) {
  const [text, setText] = useState("")
  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    const v = text.trim()
    if (!enabled || !v) return
    setText("")
    onSend(v)
  }
  const key = (e: KeyboardEvent) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit() } }
  return (
    <form className={"composer" + (enabled ? "" : " off")} autoComplete="off" onSubmit={submit}>
      <SlashText rows={2} aria-label={label} disabled={!enabled} placeholder={placeholder} value={text}
        onChange={setText} onKeyDown={key} project={project} agent={agent} context={context} />
      <div className="cbar">
        {children}
        <span className="hint" style={children ? undefined : { marginLeft: 0 }}>{enabled ? hint : ""}</span>
        {!children && <span style={{ flex: 1 }} />}
        <button className="send" type="submit" disabled={!enabled || !text.trim()}>Send <SendIcon /></button>
      </div>
    </form>
  )
}

// Codex and GitHub Copilot run as one-shot CLIs: only Claude Code takes messages during a step.
const STEERABLE = new Set(["claude-code"])
const chatty = (s: RunUI) => s.steps.filter(x => (x.status === "run" || x.status === "ask") && x.type === "agent" && STEERABLE.has(x.agent ?? ""))

export function Composer({ state, onSend }: { state: RunUI; onSend: (stepId: string, text: string) => void }) {
  const [picked, setPicked] = useState<string | null>(null)
  const targets = chatty(state), st = state.run.status
  const target: Step | undefined = targets.find(t => t.id === picked) ?? targets[0]
  const on = !!target && st !== "paused"
  const busy = state.steps.find(x => x.status === "run" && x.type === "agent")
  const placeholder = on ? `Message ${agentName(target.agent)} in ${target.name}`
    : st === "done" ? "The run is finished. Open a station to ask it about its work."
    : st === "paused" ? "Resume the run to message the agents."
    : state.pending.length ? "The run is waiting for your answer on the right."
    : ENDED.includes(st) ? "The run has ended. Open a station to ask it about its work."
    : busy ? `${agentName(busy.agent)} can't take messages during a step. Ask it a follow-up when the step finishes.`
    : "Nothing is running right now."
  return (
    <MessageBox enabled={on} placeholder={placeholder} hint="Enter to send" label="Message to the agent"
      project={state.run.project_path} agent={target?.agent} context={target?.context}
      onSend={t => target && onSend(target.id, t)}>
      <div className="to">
        {on && <>To {targets.map(t => (
          <button key={t.id} type="button" aria-pressed={t.id === target.id} onClick={() => setPicked(t.id)}>
            <i className="dotb">{t.no}</i>{t.name}
          </button>
        ))}</>}
      </div>
    </MessageBox>
  )
}
