# Background subagents: wait for them, show them, recover the fix loop

## Why

A Claude Code step that starts a background subagent ends its turn with "I'll continue when it's done". Workbench reads only up to the first result, marks the step done and disconnects. That kills the subagent, so no work lands. The fix loop then tries to continue that session, which fails with "The agent did not run: the session ended before any turn", and the run fails. Subagent-driven skills (superpowers:subagent-driven-development) hit this every time.

## Goals

1. A Claude Code step ends only when no subagent it started is still running and the main agent's last turn has ended.
2. The run screen shows subagents live: the count on the station and in the panel, and a feed line when each one starts and ends.
3. If the fix loop can't continue the old session (it ends before any turn), it starts a new session with the fix note.

## Non-goals

- Codex and Copilot. They run each step as one command to completion.
- A static "may spawn subagents" mark in the YAML or editor. The model decides at run time; a mark would be a guess.
- Background shells (`Bash` with `run_in_background`). They can run forever (dev servers), so they don't hold a step open. The SDK makes the same choice.

## Anti-goals

- A step that hangs forever. Stop still ends it, and the run budget still applies.
- Counting cost twice across the extra turns.

## Approaches

- **A, picked: track subagents from the SDK's public messages.** `TaskStartedMessage` with `task_type` `local_agent` or `local_workflow` adds a subagent. `TaskNotificationMessage`, or `TaskUpdatedMessage` with a terminal status (`completed`, `failed`, `stopped`, `killed`), removes it. A result while any are running doesn't end the step: Workbench reads the next turn, which Claude Code starts when a subagent finishes. A subagent can also end just before the main agent's turn ends; then the wake-up turn may still come. So, after a turn in which a subagent ended, Workbench waits up to 5 seconds for another turn before it ends the step.
- **B, rejected: wait on the SDK's internal run-ended event** (`client._query._run_ended_event`). It's more exact, but it's private and could break silently on an SDK upgrade.
- **C, rejected: tell pipelines not to use background subagents.** Every pipeline must remember it, and the model may ignore it.

## Design

- **Provider** (`providers/claude.py`, `_drive`):
  - Tracks running subagents by task id.
  - Emits `subagent` agent events:
    - `{"id", "name", "status": "started"}` when one starts;
    - `{"id", "name", "status": "completed" | "failed" | "stopped"}` when one ends (`killed` is shown as `stopped`);
    - `{"status": "waiting", "count": n}` when a turn ends with n still running.
  - Steps and follow-ups both use `_drive`, so both get this.
  - The step's result is the last turn's result. Claude Code's cost and usage are totals for the session, which the existing steer path already relies on.
- **Fix loop** (`engine/steps.py`):
  - A new field `StepResult.no_turn` is true when the session ended before any turn.
  - When the step was continuing its session because a check sent it back (`fixing`) and the result is `no_turn`, it runs once more with a new session and the same prompt.
  - The transcript says: `Couldn't continue its earlier session, so it starts a new one with the check's output.`
- **UI**:
  - The reducer keeps the running subagent ids per step from `subagent` events, and clears them when the step leaves `run`.
  - The station's line under its name reads `Working · 1:23 · 2 subagents`.
  - Feed lines:
    - `Started subagent: <name>`
    - `Subagent done: <name>` (failed: `Subagent failed: <name>`; stopped: `Subagent stopped: <name>`)
    - `Waiting for 2 subagents to finish.`

## Left to the builder

- Test layout: a fake SDK client for "start, result, end, wake-up turn, result", one for the 5-second wait, and a runner test for the fix-loop fallback.
