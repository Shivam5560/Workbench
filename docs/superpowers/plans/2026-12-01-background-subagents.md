# Background Subagents Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Claude Code steps wait for the background subagents they start. The run screen shows them. The fix loop recovers when it can't continue a session.

**Architecture:** `_drive` in the Claude provider tracks subagents from the SDK's task messages. It keeps reading turns while any are running, and emits `subagent` events. The engine retries a fix-loop step in a new session when the old one ends before any turn. The web reducer folds `subagent` events into a per-step count, shown in the station line and the feed.

**Tech Stack:** Python 3.12, claude-agent-sdk 0.2.189, pytest-asyncio; React/TS with vitest.

**Spec:** `docs/superpowers/specs/2026-12-01-background-subagents-design.md`

## Global Constraints

- Only `task_type` in `{"local_agent", "local_workflow"}` counts as a subagent.
- Terminal statuses: `completed`, `failed`, `stopped`, `killed`. `killed` is shown as `stopped`.
- Wait after a turn in which a subagent ended: `WAKE_WAIT_S = 5.0` (module constant, so tests can patch it).
- The step result is the last turn's `ResultMessage`. Earlier results are not added up.
- Exact copy:
  - `Couldn't continue its earlier session, so it starts a new one with the check's output.`
  - `Started subagent: <name>`, `Subagent done: <name>`, `Subagent failed: <name>`, `Subagent stopped: <name>`
  - `Waiting for 1 subagent to finish.` / `Waiting for N subagents to finish.`
  - station line: `Working · m:ss · N subagent(s)`

## Review Focus

- A subagent that never sends a terminal frame: Stop and the budget must still end the step (cancel disconnects, so the stream ends).
- A steer while subagents are running: the steer counter must not end the step early, and it must not wait forever.
- A step whose session already had a background task: a follow-up uses the same `_drive` and must also wait.
- Replay after a restart: the reducer rebuilds the subagent counts from events, and a step that ended (done, failed, or the run stopped) shows none.
- Fix-loop fallback only when continuing a session for `fixing`. A `session: continue` step that fails before any turn still fails; a new session there would lose the context it relies on.

---

### Task 1: Provider waits for subagents and emits `subagent` events

**Files:**
- Modify: `src/workbench/providers/claude.py` (`to_events`, `_drive`, `result_to_step`)
- Modify: `src/workbench/providers/base.py` (`StepResult.no_turn: bool = False`)
- Test: `tests/test_claude_adapter.py`

**Interfaces:**
- Produces:
  - AgentEvent `subagent` with data `{"id": str, "name": str, "status": "started"|"completed"|"failed"|"stopped"}` or `{"status": "waiting", "count": int}`;
  - `StepResult.no_turn` is true when `num_turns == 0` and the result is not an error;
  - `claude.WAKE_WAIT_S`.

- [ ] **Step 1: Write the failing tests.** A fake client's `receive_response` yields one turn per call:
  - `test_step_waits_for_background_subagent`:
    - turn 1: `TaskStartedMessage(task_type="local_agent", task_id="t1", description="Task 1")`, then text "waiting", then a result costing $0.10;
    - turn 2: `TaskNotificationMessage(task_id="t1", status="completed")`, then text "all done", then a result costing $0.30.
    - Assert: `r.summary == "all done"`, `r.cost_usd == 0.30`, the client was asked for 2 turns, and the `subagent` statuses were `["started", "waiting", "completed"]`.
  - `test_step_waits_briefly_for_wake_turn_after_subagent_ended`: turn 1 has started, then terminal, then a result; turn 2 is text "merged" and a result. Assert `r.summary == "merged"`.
  - `test_step_ends_when_no_wake_turn_comes`: `WAKE_WAIT_S = 0.05`. Turn 1 has started, then terminal, then a result; the second `receive_response` sleeps 1 s. Assert the step returns turn 1's summary in under 0.5 s.
  - `test_background_shell_does_not_hold_step`: `task_type="local_bash"`. Assert a single turn.
  - `test_killed_update_counts_as_stopped`: `TaskUpdatedMessage(patch={"status": "killed"})`. Assert the emitted status is `stopped`.
  - `test_result_with_no_turns_sets_no_turn`.
- [ ] **Step 2: Run** `uv run pytest tests/test_claude_adapter.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**
  - `to_events` maps the three task message types to `subagent` events. Check the subclasses before the generic `SystemMessage` branch.
  - `_drive` keeps `running: dict[id, name]` and `ended_this_turn: bool`.
  - On a `ResultMessage`, after the existing steer check:
    - if `running` is not empty: emit `waiting` and read the next turn;
    - elif `ended_this_turn`: `asyncio.wait_for(anext(it), WAKE_WAIT_S)` on the next `receive_response()`. On timeout, return the last result. Otherwise process that message and continue the turn;
    - else return.
  - A stream that ends with no result still returns `cancelled`.
- [ ] **Step 4: Run** the whole `tests/test_claude_adapter.py`. Expected: PASS, including the existing steer test.
- [ ] **Step 5: Commit** `Claude steps wait for background subagents`.

### Task 2: Fix loop starts a new session when it can't continue

**Files:**
- Modify: `src/workbench/engine/steps.py` (`agent`)
- Test: `tests/test_runner.py`

**Interfaces:**
- Consumes: `StepResult.no_turn` (Task 1).

- [ ] **Step 1: Write the failing tests.**
  - `test_fix_loop_starts_fresh_when_session_cannot_continue`:
    - a check with `on_fail: impl`, max_attempts 2, that fails the first time;
    - the fake's second `impl` request returns `StepResult(False, "s", 0, 0, "", error="The agent did not run...", no_turn=True)`;
    - the third request succeeds.
    - Assert the third request has `resume_session is None` and its prompt still holds the fix note. Assert the transcript has the exact copy and the run ends `done`.
  - `test_continue_step_with_no_turn_still_fails`: a `session: continue` step that gets a `no_turn` result fails.
- [ ] **Step 2: Run** `uv run pytest tests/test_runner.py -q -k "fresh or no_turn"`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `agent`, note `fixing_resume = resume was taken from the fixing branch`. After `run_step`, if `fixing_resume and not res.ok and res.no_turn`:
  - write the transcript line;
  - send `replace(req, resume_session=None)` through `run_step` once more;
  - add both results' usage with the existing `R._usage`.
- [ ] **Step 4: Run** the full Python suite, `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `Fix loop starts a new session when the old one can't continue`.

### Task 3: Run screen shows subagents

**Files:**
- Modify: `web/src/run/reducer.ts` (`Step.subagents?: Record<string, string>`, `case "subagent"`, clear on `step_status` leaving `run`/`ask` and on an ended `run_status`)
- Modify: `web/src/run/RunView.tsx` (the `sub` line)
- Modify: `web/src/run/StepPanel.tsx`: the list of running subagent names while it has any.
- Test: `web/src/run/reducer.test.ts`, `web/src/run/StepPanel.test.tsx`

- [ ] **Step 1: Write the failing tests.**
  - `subagent events track running subagents and feed lines`: start t1 and t2, `waiting` count 2, t1 completed. Assert `subagents == {t2: "B"}`, and the feed texts are `Started subagent: A`, `Started subagent: B`, `Waiting for 2 subagents to finish.`, `Subagent done: A`.
  - `step finishing clears its subagents`.
  - StepPanel shows `Subagents running: B` while the step has them.
- [ ] **Step 2: Run** `npm --prefix web test -- --run reducer StepPanel`. Expected: FAIL.
- [ ] **Step 3: Implement.** Feed items are `kind: "ms"`; failed and stopped get `ok: false`. The `sub` line appends ` · N subagent(s)` when there are any.
- [ ] **Step 4: Run** `npm --prefix web test -- --run` and `npm --prefix web run build`. Expected: all pass, and the build succeeds.
- [ ] **Step 5: Commit** `Run view: show running subagents`.

### Task 4: README

- [ ] Add a "Subagents" paragraph under "What each step loads, and sessions". It says:
  - a Claude Code step waits for the background subagents it starts;
  - their count shows on the station;
  - background shells don't hold a step open;
  - the fix loop starts a new session when the old one can't continue.
- [ ] Commit `README: background subagents`.

### Task 5: Usage rows merge by model name

**Why:** Claude's blended cache-write rate differs from call to call, so one model shows as several rows.

- [ ] **Failing tests:**
  - `tests/test_usage.py::test_merge_clubs_same_model_with_different_rates`: two `claude-opus-5-5` rows with different `rates`. Assert one row, tokens and usd summed, `rates is None`.
  - Same rates: assert the rates are kept.
  - `web/src/run/Usage.test.tsx`: `addRows` clubs the same model with different rates.
- [ ] **Implement:**
  - `usage.merge` and `addRows` key on `model` only.
  - Rates stay when every merged row has the same rates; otherwise they become `None`/`null`.
- [ ] **Run** both suites, then commit `Usage: one row per model`.

### Task 6: Your turn takes the whole bottom row

Mockup: https://claude.ai/artifact/LwBhNzX98gH6EyZ9f1nm6g

- [ ] **Failing tests** (`web/src/run/StepPanel.test.tsx` or `RunView` test):
  - While an ask is pending, the details, transcript and files panels are not rendered, and one `Your turn` section is.
  - For a gate, "What you're reviewing" shows the `output` of the gate's `on_send_back` step, else the step before it.
  - For an agent ask, it shows the asking step's last text.
  - With no ask pending, the old three panels show.
- [ ] **Implement:**
  - `RunView` renders a `TurnPanel` instead of `StepPanel` while `pending` is non-empty. The panel has three columns:
    - YourTurn;
    - the reviewed step's last output, as Markdown, with a "Full transcript" button that shows the normal panels until the next ask;
    - the files changed list and the facts.
  - Below 1180px: decision row on top, then reviewed output and files side by side.
  - The reducer keeps `outputs[step_id]` from `output` events.
- [ ] **Run** the tests and build, check it in demo mode, then commit `Run view: Your turn uses the whole bottom row`.
