# Fix loop, re-run from a step, step outputs, `workbench run`, prompt files: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add five pipeline features: a check `on_fail` fix loop, re-run from a step, `{{ step.output }}` in prompts, a `workbench run` CLI and `prompt_file:`.

**Architecture:** The schema changes live in `pipeline.py`. The engine changes go into the existing LangGraph compile (`graph.py`), the step runner (`steps.py`) and `runner.py`. Step outputs are stored as `output` events, so they are permanent, already folded by `_open`, and ignored by the UI reducer. Re-run is a new run whose earlier steps are carried as events, and whose graph starts at the chosen group. The CLI is a thin stdlib HTTP client. It finds the running server through `~/.workbench/server.json`.

**Tech Stack:** Python 3 + FastAPI + LangGraph + pydantic + pytest (asyncio); React + TypeScript + vitest.

**Spec:** `docs/superpowers/specs/2026-12-01-fix-loop-rerun-outputs-cli-design.md`

## Global Constraints

- Fix note tail: the last **8,000** characters of check output. Stored step output: at most **20,000** characters. `max_attempts`: default **3**, range **1–10**, counts the first run.
- Fix note text: `The check "<run>" failed (exit <N>, try <k> of <max>). End of its output:` then the tail in a fenced block.
- Missing output text: `(<step-id> has no output)`.
- CLI exit codes: **0** done, **1** failed or stopped, **2** could not start. Message when no server: `Workbench isn't running. Start it with: workbench`.
- `server.json` is mode **0600**, is written at server start and deleted on exit.
- Template regex: `\{\{\s*([A-Za-z0-9][A-Za-z0-9._-]*)\.output\s*\}\}`. No other template syntax.
- `prompt_file` is relative to the pipeline file's folder, must stay inside the project, and is exclusive with `prompt`.
- Files are never rolled back. Re-run never rewinds a run in place. Done and stopped runs still keep no checkpoints.
- UI copy follows the house style (short, plain, STE-like). Feed line: `<Check name> failed (try k of max). Sent to <Target name> with its output.`
- Run all Python tests with `uv run pytest -q`, and web tests with `npm --prefix web test`.

## Review Focus

1. **The pipeline is edited between the source run and the re-run.** A step before X was removed, added, or wasn't done in the source run. Expected: a step that is new or wasn't done refuses the re-run with a reason naming it; a removed step is ignored. (Task 4, `test_rerun_refuses_when_earlier_step_not_done`)
2. **A pipeline saved from the editor drops the new fields.** The editor writes YAML from its own model. Expected: `prompt_file`, `on_fail` and `max_attempts` survive a load-save round trip. (Task 7, `keeps prompt_file, on_fail and max_attempts on save`)
3. **The fix loop never ends when a gate sits between the target and the check.** Expected: the gate re-asks on every loop, and the tries count still stops the loop at max. (Task 3, `test_fix_loop_stops_at_max_attempts`)
4. **A step's output holds `{{ x.output }}` text itself.** Expected: it is put in once and never expanded again; rendering is a single pass. (Task 2, `test_output_is_not_expanded_twice`)
5. **A stale `server.json` after a crash.** Expected: the CLI treats a dead pid or a failed health call as "not running" (exit 2), and the next server start overwrites the file. (Task 6, `test_stale_server_file_means_not_running`)

---

### Task 1: Pipeline schema: `prompt_file`, `on_fail`, `max_attempts`, output refs

**Files:**
- Modify: `src/workbench/pipeline.py` (Step fields and `_needs`, Pipeline `_cross`, `load_pipeline`, `_dump_step`)
- Modify: `src/workbench/api.py:160-164` (`_step_json`)
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Produces:
  - `Step.prompt_file: str | None`, `Step.on_fail: str | None`, `Step.max_attempts: int | None` (None means 3 when `on_fail` is set)
  - `OUTPUT_REF: re.Pattern` (the regex above)
  - `output_refs(text: str) -> list[str]`, the referenced step ids in order
  - `render_outputs(text: str, outputs: dict[str, str]) -> tuple[str, list[str]]`, the rendered text and the ids that had no output. One `re.sub` pass.
  - `step_prompt(step: Step, pipeline_path: Path) -> str`, which reads `prompt_file` live or returns `prompt`
  - `rework_range(p: Pipeline, target: str, through: str | None = None) -> list[str]`, the step ids from the target's whole group up to and including `through` (to the end when None). This replaces the inline range in `graph.gate_node` and `Runner.answer`.
  - `_step_json` also returns `prompt_file`, `on_fail` and `max_attempts` when they are set.

- [ ] **Step 1: Write failing tests**

```python
def test_prompt_file_and_prompt_are_exclusive(): ...  # PipelineError match "prompt or prompt_file, not both"
def test_agent_needs_prompt_or_prompt_file(): ...      # existing "needs prompt" message now "needs prompt or prompt_file"
def test_prompt_file_must_exist_and_stay_inside_project(tmp_path):
    # ../outside.md -> PipelineError match "outside the project"; missing.md -> match "prompt_file not found"
def test_step_prompt_reads_file_live(tmp_path):
    # write prompts/r.md "v1", load, step_prompt -> "v1"; rewrite "v2" -> "v2" without reloading
def test_on_fail_rules():
    # on_fail later step -> "on_fail of 'c' must point to an earlier agent or action step"
    # on_fail -> gate/check/input -> same message
    # check inside parallel group with on_fail -> "a check in a parallel group cannot use on_fail"
    # max_attempts without on_fail -> "max_attempts needs on_fail"; max_attempts 0 or 11 -> pydantic range error
    # on_fail on a non-check -> "only check steps take on_fail"
def test_output_refs_must_point_earlier():
    # {{ b.output }} in a's prompt with b later -> "a refers to b.output, which must be an earlier step"
    # ref to sibling in same parallel group -> same message; ref to gate/input -> "b has no output"
    # unknown id -> "a refers to b.output, but there is no step b"
def test_render_outputs():
    assert render_outputs("x {{a.output}} y {{ b.output }}", {"a": "A"}) == ("x A y (b has no output)", ["b"])
def test_rework_range(): ...  # target inside a parallel group starts at the group's first step; `through` is inclusive
def test_save_keeps_new_fields(tmp_path): ...  # save_pipeline round-trips prompt_file, on_fail, max_attempts
```

- [ ] **Step 2: Run them and confirm they fail.** `uv run pytest tests/test_pipeline.py -q`. Expected: FAIL on import (`render_outputs`, `step_prompt` and `rework_range` don't exist yet).
- [ ] **Step 3: Implement.** Field rules go in `Step._needs`. Order and reference rules go in `Pipeline._cross`, using the `seen` index plus group membership from `groups()`. File checks go in `load_pipeline` **after** `_parsed()`, because `_parsed` is cached by text and a file can appear or vanish while the YAML stays the same. Output refs inside a `prompt_file` are checked there too. Use `Path.resolve().is_relative_to(project_root)`, where the project root is the pipeline file's `parents[2]`; pipelines always live at `<project>/<agent dir>/pipelines/`.
- [ ] **Step 4: Run them and confirm they pass,** together with the existing suite: `uv run pytest tests/test_pipeline.py tests/test_runner.py tests/test_graph.py -q`. Expected: PASS. The send-back tests prove `rework_range` didn't change behaviour.
- [ ] **Step 5: Commit** `Pipeline schema: prompt_file, on_fail, max_attempts, output refs`

### Task 2: Step outputs stored and rendered into prompts

**Files:**
- Modify: `src/workbench/providers/claude.py:149,381`, `src/workbench/providers/cli.py:202,205` (drop `[:500]`)
- Modify: `src/workbench/engine/runner.py:226` (the follow-up `reply` event shows `res.summary[:500]`)
- Modify: `src/workbench/engine/steps.py` (`agent`, `check`)
- Modify: `src/workbench/engine/runner.py` (`_Run.outputs`, filled in `_open` from `output` events)
- Test: `tests/test_runner.py`

**Interfaces:**
- Consumes: `render_outputs` and `step_prompt` (Task 1).
- Produces:
  - Event `output` with data `{"text": str}` (at most 20,000 characters), emitted by an agent or action step on success and by a check whatever its result.
  - `_Run.outputs: dict[str, str]`, the latest output per step id.
  - `Steps.check(step, state) -> tuple[int, str]`, the exit code and full output. **The return type changes**; Task 3's graph is its only caller.

- [ ] **Step 1: Write failing tests**

```python
async def test_output_of_earlier_step_goes_into_prompt(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b", prompt="use {{ a.output }}"))
    fake.script = {"a": [StepResult(True, "s", 0, 0, "x" * 600)]}
    rid = await runner.start(project, PIPE, "t", None); await until(lambda: status(runner, rid) == "done")
    assert fake.requests[1].prompt.endswith("use " + "x" * 600)   # not cut to 500
async def test_check_output_can_be_referenced(runner, project, fake): ...  # check runs `echo hi`; next prompt has "hi"
async def test_output_is_not_expanded_twice(runner, project, fake): ...    # a's summary is "{{ a.output }}"; b's prompt has it literally once
async def test_prompt_file_is_read_when_step_runs(runner, project, fake): ... # file edited between start and step -> new text used
```

- [ ] **Step 2: Run them and confirm they fail.** `uv run pytest tests/test_runner.py -q -k "output or prompt_file"`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `Steps.agent`, build the body with `step_prompt(step, run.project / row.pipeline_file)` and then `render_outputs(body, run.outputs)`. For each missing id, emit a `text` event: `<id> has no output yet, so this step runs without it.` After success, set `run.outputs[step.id]` and emit `output`. In `Steps.check`, emit `output` with `output[-20000:]` and return `(code, output)`. Update the `StepRunner` Protocol in `state.py`.
- [ ] **Step 4: Run them and confirm they pass,** along with the full Python suite. Expected: PASS.
- [ ] **Step 5: Commit** `Step outputs: keep each step's result and put it into later prompts`

### Task 3: Fix loop

**Files:**
- Modify: `src/workbench/engine/state.py` (`tries`, `fix_note`, `fixing`)
- Modify: `src/workbench/engine/graph.py` (`check_node`, new `{id}__fix` node, three-way route, retry resets tries)
- Modify: `src/workbench/engine/steps.py` (`agent` adds the fix note and resumes the target's session; new `sent_to_fix`)
- Test: `tests/test_runner.py`, `tests/test_graph.py`

**Interfaces:**
- Consumes: `Steps.check -> (code, output)` (Task 2), `rework_range` (Task 1).
- Produces:
  - `RunState.tries: Annotated[dict[str, int], operator.or_]`, `fix_note: str | None`, `fixing: str | None`. Read them with `.get()`, because old checkpoints lack them.
  - `StepRunner.sent_to_fix(step: Step, state: RunState, target: str, attempt: int, ids: list[str]) -> Awaitable[None]` emits the feed line and sets the `ids` stations to `wait`.
- Behaviour: route after a check: `done` → next; `failed`, with `on_fail` set and `tries[id] < max` → `{id}__fix`; otherwise → `{id}__failed`. On failure with `on_fail`, `check_node` writes `tries[id] += 1`, `fix_note` and `fixing = on_fail`. On pass it writes `fix_note=None, fixing=None`. `__fix` returns `Command(update={"status": {x: "wait" for x in rework_range(p, on_fail, id)}}, goto=<target group ids>)`. `__failed` retry also writes `tries={id: 0}`. In `Steps.agent`, when `state.get("fixing") == step.id` and the step has a session, it resumes that session. Every agent step adds `fix_note` to its prompt when the note is set.

- [ ] **Step 1: Write failing tests**

```python
FIXCHECK = {"id": "c", "name": "C", "type": "check", "run": "exit 1", "on_fail": "a", "max_attempts": 3}
async def test_failed_check_sends_output_to_target(runner, project, fake):
    # check: `test -f ok || (echo boom; exit 1)`; fake's "a" script creates ./ok on its 2nd call
    # expect: requests a, a; the 2nd prompt contains 'The check "' and "try 2 of 3" and "boom"; the run ends done
    # the 2nd request.resume_session == "fake-a"
async def test_fix_loop_stops_at_max_attempts(runner, project, fake):
    # FIXCHECK with a gate between a and c: approve each gate; after 3 check runs a check_failed ask opens
    # fake.requests ids == ["a", "a", "a"]; answering retry runs the check again with tries reset
async def test_fix_note_clears_when_check_passes(runner, project, fake): ...  # the step after the check has no "The check" text
async def test_fix_loop_feed_line(runner, project, fake): ...  # a text event "C failed (try 1 of 3). Sent to A with its output."
```

- [ ] **Step 2: Run them and confirm they fail.** `uv run pytest tests/test_runner.py -q -k fix`. Expected: FAIL.
- [ ] **Step 3: Implement** as described in the Behaviour line above. Build the note with `out[-8000:]`.
- [ ] **Step 4: Run them and confirm they pass,** along with the full Python suite. Expected: PASS. The existing check_failed retry and stop tests still pass.
- [ ] **Step 5: Commit** `Fix loop: a failed check sends its output to an earlier step and tries again`

### Task 4: Re-run from a step (engine and API)

**Files:**
- Modify: `src/workbench/store.py` (columns `from_run INTEGER`, `from_step TEXT`, added like the `inputs` migration; `RunRow` fields default None; `create_run(..., from_run=None, from_step=None)`)
- Modify: `src/workbench/engine/graph.py` (`compile_pipeline(p, steps, checkpointer, start: str | None = None)`: START edges go to the group holding `start`)
- Modify: `src/workbench/engine/runner.py` (`rerun_from`; `start(..., carry: tuple[int, str] | None = None)`; `_open` passes `row.from_step`; `_launch` seeds state from carried events; `_Run.values`, folded from `input` events)
- Modify: `src/workbench/api.py` (`POST /api/runs/{run_id}/rerun`, body `{"from_step": str}`, response like `/again`; snapshot `run` includes `from_run` and `from_step`)
- Test: `tests/test_runner.py`, `tests/test_api.py`, `tests/test_store.py`

**Interfaces:**
- Consumes: `output` events and `_Run.outputs` (Task 2).
- Produces:
  - `Runner.rerun_from(run_id: int, step_id: str) -> int`, the new run id. `ValueError` messages: `The run is still going.`, `Step <id> is not in the pipeline any more.`, `<name> did not finish in run <N>, so this run can't start after it.`
  - Carry events in the new run, written before launch: `step_status` `{"status": "done", "carried_from": N}`, then `session`, `output` and `input` for each carried step.
  - The snapshot's step dicts gain `"carried_from": int | None`, taken from the fold.
- Carried steps are the steps before X's group in the **current** pipeline. Each must be `done` in the source run's fold; otherwise it is refused. Start inputs, budget, title and branch are copied. The input files under the source's inputs dir are added to `self.picked`, as in `run_again`.

- [ ] **Step 1: Write failing tests**

```python
async def test_rerun_from_step_skips_earlier_steps(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b", prompt="{{ a.output }}"), agent("d"))
    # run 1 done; rid2 = await runner.rerun_from(rid1, "b"); until done
    # fake.requests ids for rid2 == ["b", "d"]; b's prompt has a's output; the store row has from_run == rid1, from_step == "b"
    # snapshot(rid2) step a: status done, carried_from rid1, cost 0
async def test_rerun_from_step_in_parallel_group_runs_whole_group(...): ...
async def test_rerun_uses_current_pipeline_file(...): ...   # edit b's prompt between runs -> new prompt used
async def test_rerun_refuses_when_earlier_step_not_done(...): ...  # source failed at a -> rerun from b refused, names A
async def test_rerun_refuses_active_run_and_unknown_step(...): ...
async def test_rerun_carries_input_step_values(...): ...
async def test_rerun_survives_restart(...): ...  # close the runner mid-run, then make_runner + recover(): graph still starts at b
def test_rerun_endpoint(client...): ...  # 200 with run_id; 409 with the message on refusal
```

- [ ] **Step 2: Run them and confirm they fail.** `uv run pytest tests/test_runner.py tests/test_api.py -q -k rerun`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `_launch`, set the state to `initial_state(id)` overlaid with the done statuses from `r.status`, plus `r.sessions` and `r.values`. These are empty for a normal run, so one code path serves both.
- [ ] **Step 4: Run them and confirm they pass,** along with the full Python suite. Expected: PASS.
- [ ] **Step 5: Commit** `Re-run a finished run from a chosen step`

### Task 5: `workbench run` CLI

**Files:**
- Modify: `src/workbench/cli.py` (write and delete `server.json`; dispatch `argv[0] == "run"` to `cli_run.main`)
- Create: `src/workbench/cli_run.py`
- Modify: `src/workbench/api.py` (`create_app(..., cli_token: str | None = None)`; the guard accepts either token; `StartRun.files_from_cli: bool = False`, honoured only when the request carried the CLI token, adds the resolved paths of `files` inputs to `runner.picked`)
- Test: `tests/test_cli.py`, `tests/test_api_guard.py`

**Interfaces:**
- Produces:
  - `server.json`: `{"url": "http://127.0.0.1:<port>", "token": <browser token>, "cli_token": <new_token()>, "pid": os.getpid()}`, written with `os.open(..., 0o600)`. It is deleted in a `finally` around `Server.run()`, and only when its pid is our own.
  - `cli_run.main(argv: list[str]) -> int` (the exit code) and `cli_run.parse_inputs(p: Pipeline, pairs: list[str], cwd: Path) -> dict`. List kinds (`multichoice`, `links`, `files`) collect repeats. `yesno` takes yes/no/true/false. `files` become absolute paths. An unknown key exits 2 with `No input called <key> in <pipeline>.`
  - Flow: read `server.json` → `GET /api/health` (a dead pid or error → exit 2 with the message) → `POST /api/projects {"path": project}` → resolve the pipeline (an existing path, else `<agent dir>/pipelines/<name>[.yaml]` across `AGENT_DIRS`) → `POST /api/projects/{key}/runs`. On a 4xx, print the server's `error` and exit 2. Then print `Run <id> started: <url>/?t=<token>`. `--wait` polls `GET /api/runs/{id}` every 2 s: it prints `<no> <name>: done|failed` once per change, prints `Needs you: <url>/?t=<token>` once per new pending ask, and ends with exit 0 for done or 1 for failed or stopped.
  - Requests use `urllib.request` with the `x-workbench-token: <cli_token>` header. No new dependencies.

- [ ] **Step 1: Write failing tests**

```python
def test_server_file_written_0600_and_removed(tmp_path, monkeypatch): ...   # patch uvicorn.Server.run; check mode & removal
def test_stale_server_file_means_not_running(tmp_path, capsys): ...          # pid of a dead process -> main returns 2, prints the message
def test_parse_inputs_kinds(): ...                                           # repeats -> list, yesno -> bool, files -> abs, unknown -> SystemExit 2
def test_run_starts_and_waits(live_server_fixture): ...  # spin up create_app with the fake provider via uvicorn in a thread on a free port;
                                                         # main(["run", "p", str(project), "--wait"]) == 0
def test_files_from_cli_needs_cli_token(client_factory): ...  # browser token + files_from_cli -> files refused as not picked
```

- [ ] **Step 2: Run them and confirm they fail.** `uv run pytest tests/test_cli.py tests/test_api_guard.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** as described in the Interfaces block above.
- [ ] **Step 4: Run them and confirm they pass,** along with the full Python suite. Expected: PASS.
- [ ] **Step 5: Commit** `workbench run: start a run from the terminal and wait for it`

### Task 6: Editor keeps and edits the new fields

**Files:**
- Modify: `web/src/editor/model.ts` (`StepJson` and `EdNode` gain `prompt_file`, and `onFail`/`tries` for checks; `fromPipeline`, `toPipelineJson`, `newNode`)
- Modify: `web/src/editor/yaml.ts` (write `prompt_file` instead of `prompt` when set; `on_fail`, and `max_attempts` only when not 3)
- Modify: `web/src/editor/Inspector.tsx` (check: **On fail, send to** select of earlier agent/action stations plus "Nowhere (stop and ask me)", and **Tries** number 1–10 shown when one is picked; agent/action with `prompt_file`: show `Instructions from <file>` read-only, from `GET /api/projects/{key}/pipelines/prompt-file?path=`, with the note "Edit this file to change the instructions.")
- Modify: `src/workbench/api.py` (that GET: resolved inside the project, text only, 64 KB cap)
- Test: `web/src/editor/model.test.ts`, `web/src/editor/yaml.test.ts`, `web/src/editor/Inspector.test.tsx`, `tests/test_api.py`

- [ ] **Step 1: Write failing tests:** `keeps prompt_file, on_fail and max_attempts on save` (fromPipeline → toYaml contains all three); `on fail lists only earlier agent and action stations`; `prompt file shows read-only`; API: the prompt-file GET refuses `../x`.
- [ ] **Step 2: Run them and confirm they fail.** `npm --prefix web test` and `uv run pytest tests/test_api.py -q -k prompt_file`. Expected: FAIL.
- [ ] **Step 3: Implement.** The run graph draws a check's `on_fail` as a loop edge: `RunView.tsx:93` sets `backTo: s.on_send_back ?? s.on_fail`, and the snapshot step dict gains `on_fail`.
- [ ] **Step 4: Run them and confirm they pass.** Expected: PASS, and `npm --prefix web run build` succeeds.
- [ ] **Step 5: Commit** `Editor: on-fail target, tries, and prompt files`

### Task 7: Run view: Re-run from here, carried stations, source link

**Files:**
- Modify: `web/src/api.ts` (`rerunFrom(runId, stepId)`)
- Modify: `web/src/run/StepPanel.tsx` (on an ended run, a **Re-run from here** button; for a carried station, the note `Carried from run <N>`)
- Modify: `web/src/run/RunView.tsx` (prop `onOpenRun(runId)`; header shows `From run <N> at <step name>` as a button that opens it)
- Modify: `web/src/App.tsx:94` (pass `onOpenRun={id => choose(id, run.key)}`)
- Modify: `web/src/run/reducer.ts` (`step_status` keeps `carried_from`)
- Test: `web/src/run/StepPanel.test.tsx`, `web/src/run/reducer.test.ts`

- [ ] **Step 1: Write failing tests:** `re-run button only on ended runs`; `clicking it calls rerunFrom and opens the new run`; `carried station says Carried from run 40`; the reducer keeps `carried_from`.
- [ ] **Step 2: Run them and confirm they fail.** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement.** On a refusal (409), the button shows the server's message inline, the same way HistoryView's `fail` does.
- [ ] **Step 4: Run them and confirm they pass,** then build with `npm --prefix web run build`. Expected: PASS.
- [ ] **Step 5: Commit** `Run view: re-run from a station`

### Task 8: README and an end-to-end check

**Files:**
- Modify: `README.md` (new short sections: "Fix loop", "Re-run from a step", "Step outputs in prompts", "Prompt files", "Start a run from the terminal")
- Test: manual `WORKBENCH_FAKE=1 workbench --no-browser` plus `workbench run` against the demo project

- [ ] **Step 1: Write the README sections,** with the exact values from the Global Constraints.
- [ ] **Step 2: Run** `uv run pytest -q && npm --prefix web test`. Expected: all pass.
- [ ] **Step 3: Smoke test.** Start the fake server, then run `workbench run jira-to-mr tests/fixtures/demo-project --wait`. Expected: it prints the URL and "Needs you" at the first gate; approve in the browser; it exits 0.
- [ ] **Step 4: Commit** `README: fix loop, re-run, outputs, prompt files, workbench run`
