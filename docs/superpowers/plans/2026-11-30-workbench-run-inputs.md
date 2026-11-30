# Workbench Run Inputs, Input Steps and Question Cards Implementation Plan (Plan 5)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Review:** one whole-branch review at the end (Task 13), on the most capable model. There are no per-task reviews (user rule). Each task still ends green and committed.
>
> **Tiers:** every task heading carries an implementer tier. `haiku` tasks give the complete text to transcribe. `sonnet` tasks give signatures, tests and exact values and need judgment for the bodies. `opus` is the final review.
>
> **Branch:** before Task 1, from an up-to-date `main`: `git checkout -b feat/run-inputs`. Never `git add -A`: `workbench.zip` sits untracked in the repo root and must stay out of every commit. Add the paths each task names.
>
> **Live check (Task 1):** the live tests need the user's Claude Code login and cost money. The implementer writes them and confirms they skip. The **controller** runs them with `WORKBENCH_LIVE=1` and records the result. Do not assume they passed. Task 6 waits on that result.

**Goal:** A pipeline declares typed fields once. They show up on the Start run form (`inputs:`), as a mid-run form card (`type: input` steps), and as choice cards when a Claude Code step calls `AskUserQuestion`. Attached files are copied into the run and given to steps read-only. Every value appears in later prompts, and every station's kind shows on the line map.

**Architecture:**
- `pipeline.py` gains `InputField`/`FieldOption`, `Pipeline.inputs`, `Step.fields` and the `input` step type.
- A new `inputs.py` owns run values: validating them against fields and the picker's trusted paths, copying files into `<home>/runs/<run_id>/inputs/`, and the `Inputs:` block every prompt starts with.
- Start inputs live in `runs.inputs` (JSON). Input-step answers live in `RunState.values` (checkpointed, dict-merge reducer) and in an `input` event.
- An input step is a graph interrupt, like a gate. A question is a live ask, like a permission ask. The Claude provider turns `AskUserQuestion` into a `QuestionAsk` and answers it through `updated_input` (or the Task 1 fallback).
- The run's `inputs` folder rides the existing linked-folder path as a read-only `LinkedFolder`. Claude gets it in `add_dirs` and its guard refuses writes there. Copilot gets `--add-dir`. Codex reads the path from the prompt, because it has no read-only extra dirs. No provider code changes for this.
- The web app gets one shared field-controls component, used by the Start form, the input card and the editor preview. It also gets the question card, kind shapes and glyphs on the line map, and a field-list editor.

**Tech Stack:** no new dependencies. Backend: FastAPI, LangGraph, claude-agent-sdk 0.2.189, tkinter (the file dialog). Frontend: React 18 and Vitest.

**Spec:** `docs/superpowers/specs/2026-11-30-workbench-run-inputs-design.md`, including "Settled after the builder check". Earlier plans for what exists: `docs/superpowers/plans/2026-11-29-workbench-agents-settings.md` and the ones it lists.

## Global Constraints

- Every Global Constraint of Plans 1 to 4 still holds.
- **Backwards compatible:** pipeline YAML without `inputs:` or input steps loads, lists and saves as before. A run DB without `runs.inputs` gains the column with `ALTER TABLE`. A checkpoint without `values` runs as if it were `{}`.
- **Field schema** (verbatim from the spec):
  - `id` matches `[A-Za-z0-9][A-Za-z0-9._-]*` and is unique across the whole pipeline (start inputs and every input step);
  - `kind` is one of `text | longtext | choice | multichoice | links | files | yesno`;
  - `required` defaults to false; `help` and `default` are optional;
  - `options` are for choice and multichoice only, at least 2, each a string or `{label, description}`; the first is the recommended one;
  - a `default` must fit the kind, and a `default` on `files` or `links` is rejected when the pipeline loads.
- **Values:** text/longtext → string; choice → one option label; multichoice → list of labels; links → list of `http`/`https` URLs; files → list of copied paths; yesno → bool. An empty optional field is left out.
- **Files:** copied to `<home>/runs/<run_id>/inputs/<name>`. A name clash gets `-2`, `-3` before the suffix. Limits: 50 MB per file and 200 MB per run. Over a limit is a 422 before anything is copied. Only paths returned by `/api/pick-files` this session are accepted (Run again also trusts the old run's own copies). Anything else is a 422.
- **Input step:** `type: input`, `fields:` (at least one), no `prompt`/`run`/`agent`/`on_send_back`. It can't run in a parallel group. It can be a send-back target.
- **Prompt head**, exact layout, for every agent and action step:
  ```
  Run: <title>
  Inputs:
  - <label>: <value>

  <step prompt>
  ```
  Only fields with values appear, in pipeline order (start inputs, then input steps in step order). Lists are joined with `", "`. yesno reads `Yes`/`No`. A files field's label gets ` (read-only copies)`. When two fields share a label, each shows `<label> [<id>]`. With no values the head stays `Run: <title>` (as today).
- **Asks:** `input` with decision `submit`; `question` with decisions `answer` / `skip`. `question` is in `LIVE_KINDS`.
- **Question copy** (verbatim):
  - Skip: `The user skipped this question. Go on with your recommended option and say which one you picked.`
  - Fallback answer: `The user answered: <question>: <answer>; <question>: <answer>`.
  - Multi-select labels are joined with `", "`. Other sends the typed text.
- **Copy this plan sets** (final):
  - Station card: `Asking you a question`. Station sub lines: `Input`, `Gate`, `Check`, `Action`.
  - Cards: input card title = the step name, button `Submit`. Question card title `<Agent> has a question` (or `has <n> questions`), buttons `Submit` and `Skip`, Other box label `Other`.
  - Status and alerts: `is asking you a question`, `Asking you a question`, `is waiting for your input`, `Waiting for your input`.
  - File dialog 501: `No file dialog on this machine.`
- **DESIGN.md:** red only for Your turn; mono only for paths and commands (copied file names are paths: mono).
- **Out of scope:** Codex/Copilot questions; browser uploads; validation beyond required, options, link scheme and files; conditional fields; deleting runs (none exists yet, so nothing removes an `inputs` folder; see Later plans).

## Review Focus

1. **A path the picker didn't return (typed, pasted, or from an old session), or a picked file deleted or grown past 50 MB before Start.** Start answers 422 naming the field. No run row is created and nothing is copied. *(Task 4: `test_start_refuses_unpicked_missing_or_large_files`)*
2. **Two picked files with the same name from different folders, or a re-submitted input step.** The copies are `spec.pdf` and `spec-2.pdf`, and both reach the prompt. A re-submit deletes that field's earlier copies and the prompt lists only the new ones. *(Task 3: `test_copy_files_renames_clashes`. Task 5: `test_resubmit_replaces_values_and_old_copies`)*
3. **A question card with a multi-select, Other text, or a missing answer.** Submit stays disabled until every question has an answer. The server refuses an answer set that misses a question (400), and the agent gets `"A, B"` / the typed text. *(Task 6: `test_question_answers_must_cover_every_question`. Task 8: `question card needs one answer per question and sends other text`)*
4. **A Workbench restart while a card is open.** An input card comes back with the same ask id and its prefilled values. A question card expires, and the step resumes its session so the agent asks again. *(Task 5: `test_input_ask_survives_restart`. Task 6: `test_question_ask_expires_on_restart_and_step_resumes`)*
5. **Old data.** An old pipeline file saves byte-identical. An old DB gains `runs.inputs`. A checkpoint written before `values` existed resumes. *(Task 2: `test_save_without_inputs_is_unchanged`. Task 4: `test_old_db_gains_inputs_column`. Task 5: `test_state_without_values_builds_the_plain_prompt`)*

---

## File Structure

```
src/workbench/
  pipeline.py           # + FieldOption, InputField, Pipeline.inputs, Step.fields, type "input", all_fields(); save dumps them
  inputs.py             # NEW: InputError, FILE_LIMIT/RUN_LIMIT, inputs_dir, check_values, copy_files, prompt_head
  store.py              # + runs.inputs column (migration), RunRow.inputs, set_inputs
  api.py                # + /api/pick-files, StartRun.inputs, Answer.values, 422 with field; inputs/fields in pipeline JSON
  audit.py              # lines for input and question asks/answers
  engine/state.py       # + RunState.values
  engine/asks.py        # + "input", "question" kinds
  engine/graph.py       # + input_node
  engine/runner.py      # start(inputs), run_again copies, answer(values), picked set, input/question payloads
  engine/steps.py       # prompt_head, read-only inputs folder, question asks
  providers/base.py     # + QuestionAsk; Ask may return answers
  providers/claude.py   # + ask_questions hook, AskUserQuestion in can_use_tool
  providers/fake.py     # scripts may contain QuestionAsk
tests/
  test_claude_live.py   # + question and plugin-skill live checks
  test_inputs.py        # NEW
  fixtures/run-inputs.editor.yaml  # NEW: golden YAML shared by pytest and vitest
web/src/
  fields/Fields.tsx     # NEW: FieldJson types, FieldInputs, initialValues, missingRequired, cleanValues
  api.ts                # + pickFiles, inputs on startRun/PipelineInfo
  home/ProjectPage.tsx  # start inputs on the form
  run/YourTurn.tsx      # + InputCard, QuestionCard
  run/reducer.ts        # + kinds, answer texts
  run/useRun.ts         # answer sends values
  run/RunView.tsx, shell/alerts.ts, home/status.ts   # status copy for the new asks; kind sub lines
  run/StationCard.tsx, run/StepPanel.tsx            # kind name, "Asking you a question", input step record
  lineMap/layout.ts, lineMap/LineMap.tsx            # "input" type, KIND_SUB, shapes and glyphs
  editor/model.ts, editor/yaml.ts, editor/Inspector.tsx, editor/EditorView.tsx
  editor/FieldsEditor.tsx   # NEW: field list editor (Inspector and Run inputs panel)
../broker-buddy/.claude/pipelines/sdlc.yaml        # Task 11 (edited, not committed)
```

---

### Task 1: Live checks: AskUserQuestion answers, hook "ask" over an allow rule, plugin skill [tier: sonnet]

**Files:**
- Modify: `tests/test_claude_live.py`
- Modify: `src/workbench/providers/claude.py` (module docstring only, with the result the controller records)

**Interfaces:**
- Consumes: the raw SDK (`ClaudeSDKClient`, `ClaudeAgentOptions`, `HookMatcher`, `PermissionResultAllow`, `PermissionResultDeny`) and `ClaudeCodeProvider`.
- Produces: one recorded fact for Task 6, either "`updated_input` answers reach the agent" or "use the deny fallback". Record it in the claude.py docstring and as the value of `ANSWERS_VIA_INPUT` in Task 6.

- [ ] **Step 1: Write three live tests** (they use the module's existing `pytestmark` skip). The project is `tmp_path` with `.claude/settings.local.json` = `{"permissions": {"allow": ["AskUserQuestion"]}}`. Options: `cwd=tmp_path`, `setting_sources=["project", "local"]`, `permission_mode="default"`, a PreToolUse `HookMatcher(hooks=[hook], on_failure="block")` whose hook answers `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "question"}}` for `AskUserQuestion` and `{}` otherwise, and `max_budget_usd=0.5`. The prompt for both question tests is: `Use the AskUserQuestion tool to ask me one question: which colour I prefer, with the options Red and Blue. Then reply with only the colour I chose.`

```python
async def test_question_answers_via_updated_input_reach_the_agent(tmp_path):
    # can_use_tool records the call and returns
    # PermissionResultAllow(updated_input={**inp, "answers": {inp["questions"][0]["question"]: "Blue"}})
    ...
    assert seen == ["AskUserQuestion"]          # the hook's "ask" beat the allow rule
    assert "blue" in final_text.lower() and "red" not in final_text.lower()

async def test_question_answer_via_deny_message_reaches_the_agent(tmp_path):
    # can_use_tool returns PermissionResultDeny(message=f"The user answered: {q}: Blue")
    ...
    assert seen == ["AskUserQuestion"]
    assert "blue" in final_text.lower()

async def test_step_can_invoke_a_plugin_skill(tmp_path):
    # ClaudeCodeProvider().run_step with setting_sources user/project/local (as shipped), ask -> "allow_once",
    # prompt: "Invoke the skill ponytail:ponytail-help with the Skill tool, then reply with its first heading."
    ...
    assert r.ok
    assert any(e.kind == "tool" and e.data["verb"] == "Skill" for e in events)
    assert not any(e.kind == "tool_result" and e.data["is_error"] for e in events)
```

`final_text` is the last `TextBlock` text of the turn.

- [ ] **Step 2: Confirm they skip.** Run `uv run python -m pytest tests/test_claude_live.py -q`. Expected: `5 skipped`.
- [ ] **Step 3: Commit** `test: live checks for AskUserQuestion answers and plugin skills`.
- [ ] **Step 4 (controller):** run `WORKBENCH_LIVE=1 uv run python -m pytest tests/test_claude_live.py -k "question or skill" -v` with the user's login. Then record the outcome in the claude.py docstring under a new "AskUserQuestion (live, 2026-11-30)" paragraph:
  - **Both question tests pass:** `ANSWERS_VIA_INPUT = True`.
  - **Only the deny test passes:** `ANSWERS_VIA_INPUT = False`.
  - **`seen == []` (the allow rule skipped the hook's "ask"):** stop and tell the user. Settled item 3 has no fallback for that.
  - **The skill test fails:** note it in the README's Skills line in Task 12 and tell the user. It does not block the plan.

  Commit `docs: record the AskUserQuestion live check`.

---

### Task 2: Field schema and input steps in the pipeline [tier: sonnet]

**Files:**
- Modify: `src/workbench/pipeline.py`, `src/workbench/api.py` (`_step_json`, the pipelines list, `pipeline_file_get`)
- Create: `tests/fixtures/run-inputs.editor.yaml`
- Test: `tests/test_pipeline.py`, `tests/test_api.py`

**Interfaces:**
- Produces:
  - `FieldKind = Literal["text", "longtext", "choice", "multichoice", "links", "files", "yesno"]`
  - `class FieldOption(BaseModel)`: `label: str`, `description: str | None = None`. A bare string validates as `{label: s}`.
  - `class InputField(BaseModel)` (extra forbid): `id` (the step-id pattern), `label: str`, `kind: FieldKind`, `required: bool = False`, `help: str | None = None`, `default: Any = None`, `options: list[FieldOption] = []`. The name avoids pydantic's `Field`, which `pipeline.py` already imports.
  - `Step.type` gains `"input"`. `Step.fields: list[InputField] = []`.
  - `Pipeline.inputs: list[InputField] = []`.
  - `all_fields(p: Pipeline) -> list[InputField]`: `p.inputs`, then each input step's fields in step order.
  - `field_json(f: InputField) -> dict`: `f.model_dump(mode="json")`, with options always as `{label, description}`.
  - API JSON: each pipeline in `GET /api/projects/{key}/pipelines` gets `"inputs": [field_json...]`. `_step_json` gets `"fields"`. `pipeline_file_get`'s `pipeline` gets `"inputs"`.

- [ ] **Step 1: Write the failing tests.** Add cases to `test_validation_rules`, each a YAML doc and the message it must contain:
  - input step with no fields: `"input step 'x' needs fields"`
  - input step with prompt, run or agent: `"input step 'x' takes only fields"`
  - input step with on_send_back: `"input step 'x' cannot send back"`
  - fields on a non-input step: `"only input steps have fields"`
  - input step in a parallel group: `"input cannot run in parallel"`
  - choice with 1 option: `"needs at least 2 options"`
  - options on a text field: `"only choice fields have options"`
  - choice default not an option: `"default must be one of the options"`
  - multichoice default not a list of options: `"default must be one of the options"`
  - `default` on files or links: `"files and links fields take no default"`
  - yesno default `"x"`: `"default must be true or false"`
  - the same field id in `inputs` and in a step: `"duplicate field id 'jira'"`
  - bad field id `-a`: `"should match pattern"`

  Then:

```python
def test_inputs_and_input_steps_load(tmp_path):
    p = load_pipeline(FIXTURES / "run-inputs.editor.yaml")
    assert [f.id for f in all_fields(p)] == ["jira", "links", "docs", "request", "depth"]
    depth = all_fields(p)[-1]
    assert depth.options[0] == FieldOption(label="Medium") and depth.options[1].description == "Fast, fewer findings"

def test_save_round_trips_inputs_and_fields(tmp_path):
    p = load_pipeline(FIXTURES / "run-inputs.editor.yaml")
    out = save_pipeline(tmp_path, p, "x.yaml")
    assert load_pipeline(out) == p

def test_save_without_inputs_is_unchanged(tmp_path):
    # an existing fixture without inputs: saved text has no "inputs:" or "fields:" key
    ...

def test_pipelines_list_and_file_carry_inputs(api, project):   # tests/test_api.py
    # write the fixture into the project; GET pipelines -> pipelines[i]["inputs"][0]["id"] == "jira"
    # GET pipelines/file -> pipeline["inputs"] and the input step's "fields" present
```

  `run-inputs.editor.yaml` is a 3-step pipeline: an agent step `intake`, an input step `review-depth` and an agent step `review`. It has the four SDLC start inputs (`jira` text, `links` links, `docs` files, `request` longtext with help `Describe it if there's no ticket`). The input step holds `depth`, a required choice with options `Medium`, `{label: Low, description: Fast, fewer findings}`, `High`, `Skip` and `default: Medium`. Write it in exactly the layout Task 10's `toYaml` emits. Task 10's golden test reads the same file.

- [ ] **Step 2: Run them.** `uv run python -m pytest tests/test_pipeline.py tests/test_api.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** Field checks go in an `InputField` model validator. The input-step rules go in `Step._needs`, the parallel rule in `Parallel._rules`, and the field-id uniqueness check in `Pipeline._cross`.
  - `_dump_step` drops `fields` when empty. For input steps it also drops `approver`.
  - `save_pipeline` writes `inputs` after `agent` only when there are some.
  - A field dumps with `exclude_defaults=True`. An option with no description dumps as its bare label.
- [ ] **Step 4: Run** `uv run python -m pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: typed fields, run inputs and input steps in the pipeline schema`.

---

### Task 3: Run values: validation, file copies, prompt head [tier: sonnet]

**Files:**
- Create: `src/workbench/inputs.py`
- Test: `tests/test_inputs.py`

**Interfaces:**
- Consumes: `InputField`, `all_fields` (Task 2).
- Produces:
  - `MB = 1024 * 1024`, `FILE_LIMIT = 50 * MB`, `RUN_LIMIT = 200 * MB`
  - `class InputError(ValueError)`: `__init__(self, field: str, message: str)`, with `.field`. `str(e)` is the message.
  - `inputs_dir(home: Path, run_id: int) -> Path`: `home / "runs" / str(run_id) / "inputs"`
  - `check_values(fields: list[InputField], values: dict[str, Any], trusted: set[str], room: int = RUN_LIMIT) -> dict[str, Any]`:
    - returns the cleaned values, with empty optional values left out;
    - raises `InputError` for an unknown id, a missing required field, a wrong type, an unknown option label, a link that isn't http/https, a file not in `trusted` (compared as `str(Path(p).resolve())`), a missing or non-file path, a file over `FILE_LIMIT`, or file sizes summing over `room`.
  - `copy_files(fields: list[InputField], values: dict[str, Any], dest: Path) -> dict[str, Any]`: copies every files-field path into `dest` (created as needed) with `shutil.copy2`. A clash gets `-2`, `-3`, … before the suffix. Returns the values with copied absolute paths in place of the originals.
  - `prompt_head(title: str, fields: list[InputField], values: dict[str, Any]) -> str`: the Global Constraints layout, without the trailing blank line and prompt.

- [ ] **Step 1: Write the failing tests.**

```python
def test_check_values_cleans_and_drops_empty_optionals(): ...
    # {"jira": "ABC-1", "request": "", "links": []} -> {"jira": "ABC-1"}
@pytest.mark.parametrize("values,field,msg", [
    ({"nope": "x"}, "nope", "unknown field"),
    ({}, "depth", "is required"),
    ({"depth": "Huge"}, "depth", "not one of the options"),
    ({"links": ["file:///etc/passwd"]}, "links", "http or https"),
    ({"links": ["javascript:alert(1)"]}, "links", "http or https"),
    ({"tags": ["Low", "Nope"]}, "tags", "not one of the options"),   # multichoice
    ({"ok": "yes"}, "ok", "true or false"),                          # yesno
])
def test_check_values_refuses(values, field, msg): ...   # e.value.field == field and msg in str(e.value)
def test_files_must_be_picked_exist_and_fit(tmp_path): ...
    # untrusted path -> "was not picked"; trusted but deleted -> "not found";
    # a 50 MB + 1 sparse file -> "over 50 MB"; two 30 MB files with room=50*MB -> "over 200 MB" message names the run limit
def test_copy_files_renames_clashes(tmp_path): ...
    # a/spec.pdf and b/spec.pdf -> dest/spec.pdf and dest/spec-2.pdf; originals untouched
def test_prompt_head_layout():
    assert prompt_head("T", FIELDS, {}) == "Run: T"
    assert prompt_head("T", FIELDS, {"jira": "ABC-123", "links": ["https://a", "https://b"],
                                     "docs": [r"C:\h\runs\4\inputs\spec.pdf"], "depth": "Medium", "ok": False}) == (
        "Run: T\nInputs:\n- Jira ticket: ABC-123\n- Links: https://a, https://b\n"
        "- Docs (read-only copies): C:\\h\\runs\\4\\inputs\\spec.pdf\n- Review depth: Medium\n- Ready: No")
def test_prompt_head_names_ids_for_shared_labels(): ...  # two fields labelled "Notes" -> "- Notes [a]: x", "- Notes [b]: y"
```

  Use a sparse file (`f.truncate(n)`) for the size tests.

- [ ] **Step 2: Run** `uv run python -m pytest tests/test_inputs.py -q`. Expected: FAIL (no module).
- [ ] **Step 3: Implement** `inputs.py` to the signatures. The 422 wording is the builder's call (spec "Left to the builder"). It must contain the substrings the tests use.
- [ ] **Step 4: Run** `uv run python -m pytest tests/test_inputs.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: run values: validation, file copies and the prompt head`.

---

### Task 4: Store, start inputs, file picker, run again [tier: sonnet]

**Files:**
- Modify: `src/workbench/store.py`, `src/workbench/engine/runner.py` (`__init__`, `start`, `run_again`), `src/workbench/api.py`
- Test: `tests/test_store.py`, `tests/test_runner.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: Task 3's `check_values`, `copy_files`, `inputs_dir`, `InputError`, `RUN_LIMIT`.
- Produces:
  - `RunRow.inputs: dict` (last field, default `{}`), decoded from JSON in `_run`. `Store.set_inputs(run_id: int, values: dict) -> None`. On open, `Store.__init__` adds `inputs TEXT` with `ALTER TABLE runs ADD COLUMN` when `PRAGMA table_info(runs)` lacks it.
  - `Runner.picked: set[str]`: resolved paths the file dialog returned this session.
  - `Runner.start(project, pipeline_file, title, branch, budget_usd=5.0, inputs: dict | None = None) -> int`:
    1. `check_values(p.inputs, inputs or {}, self.picked)` runs before `create_run`;
    2. after it, `set_inputs(rid, await asyncio.to_thread(copy_files, p.inputs, clean, inputs_dir(self.store.home, rid)))`;
    3. then the slot and launch, as today.
  - `Runner.run_again`: adds the old run's file values that lie inside its own `inputs_dir` to `self.picked`, then calls `start(..., inputs=row.inputs)`.
  - `pick_files() -> list[str]` in api.py: tkinter `filedialog.askopenfilenames`, same setup as `pick_folder`. `POST /api/pick-files` shares `_PICKING`: 409 `A file dialog is already open.` and 501 `No file dialog on this machine.`. It returns `{"paths": [...]}` and adds each resolved path to `svc.runner.picked`.
  - `StartRun.inputs: dict[str, Any] = {}`. In `start_run`, `InputError` → `JSONResponse({"error": str(e), "field": e.field}, 422)`, caught before the existing 400.

- [ ] **Step 1: Write the failing tests.**

```python
def test_old_db_gains_inputs_column(tmp_path):            # test_store.py
    # create workbench.sqlite with the old runs schema and one row; Store(home).get_run(1).inputs == {}
def test_set_inputs_round_trips(tmp_path): ...
async def test_start_copies_picked_files_and_stores_inputs(tmp_home, fake, project):   # test_runner.py
    # pipeline with inputs jira(text) + docs(files); runner.picked = {str(f)}; start(..., inputs={...})
    # -> get_run(rid).inputs["docs"] == [str(inputs_dir(home, rid) / "spec.pdf")] and the copy exists
async def test_start_refuses_unpicked_missing_or_large_files(tmp_home, fake, project):
    # each case raises InputError and store.recent_runs(5) == [] and no <home>/runs folder
async def test_run_again_copies_inputs_into_the_new_run(tmp_home, fake, project):
    # new run's docs path is under inputs_dir(home, new_id), file content equal, old copy still there
def test_pick_files_returns_paths_and_trusts_them(api, tmp_path, monkeypatch):           # test_api.py
    # monkeypatch api.pick_files -> [str(f)]; POST /api/pick-files == {"paths": [str(f)]}; then start with it -> 200
def test_pick_files_without_dialog_is_501(api, monkeypatch): ...   # body error == "No file dialog on this machine."
def test_start_with_bad_input_is_422_with_field(api, project): ...  # {"error": ..., "field": "jira"}
```

- [ ] **Step 2: Run** `uv run python -m pytest tests/test_store.py tests/test_runner.py tests/test_api.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** to the Interfaces.
- [ ] **Step 4: Run** `uv run python -m pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: start inputs, file picker and inputs copied into the run`.

---

### Task 5: Engine: input steps, values in prompts, read-only copies [tier: sonnet]

**Files:**
- Modify: `src/workbench/engine/state.py`, `engine/asks.py`, `engine/graph.py`, `engine/runner.py` (`answer`, `_await_answer`), `engine/steps.py` (`agent`), `src/workbench/api.py` (`Answer`, `answer` route), `src/workbench/audit.py`
- Test: `tests/test_graph.py`, `tests/test_runner.py`, `tests/test_audit.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: Tasks 2 to 4.
- Produces:
  - `RunState.values: Annotated[dict[str, Any], operator.or_]`, with `initial_state` setting it to `{}`. Readers use `state.get("values") or {}`, because old checkpoints lack it.
  - `AskKind` adds `"input"` and `"question"`. `DECISIONS["input"] = ("submit",)` and `DECISIONS["question"] = ("answer", "skip")`. `LIVE_KINDS = ("permission", "folder", "question")`. `question` is used in Task 6.
  - Graph `input_node(s, nxt)`:
    1. interrupts with `{"kind": "input", "step": s.id, "values": {f.id: v for this step's fields that have a value in state values}}`;
    2. on `{"decision": "submit", "values": v}` returns `Command(update={"values": v, "status": {s.id: "done"}}, goto=nxt)`;
    3. raises `ValueError` otherwise.
  - The ask future's result is now `(decision, extra)`. `extra` is the note for a gate, the values for input and question, and `None` otherwise. `_await_answer` resumes an input with `{"decision": decision, "values": extra}`. It opens an input ask with payload `{"fields": [field_json(f)...], "values": it.value.get("values", {})}`.
  - `Runner.answer(run_id, ask_id, decision, note=None, values: dict | None = None)` for `input`:
    1. `check_values(step.fields, values or {}, self.picked | prior file paths, room)`, where `room` is `RUN_LIMIT` minus the bytes already in the run's inputs folder, not counting this field's prior files;
    2. deletes this field's prior copies (only paths inside `inputs_dir`);
    3. copies the new files;
    4. emits an `input` event `{"values": copied}`;
    5. resolves `(decision, copied)`.

    The `answer` event data gains `"values"`. `InputError` reaches the route, which answers `422 {"error", "field"}`.
  - `Steps.agent` builds the prompt as `prompt_head(row.title, all_fields(run.pipeline), {**row.inputs, **(state.get("values") or {})}) + "\n\n" + (step.prompt or "")`. The note line stays as it is. When `inputs_dir(R.store.home, run.id)` exists, `folders` gains `LinkedFolder(d.resolve(), str(d.resolve()), "read", "Run inputs")`.
  - `api.Answer.values: dict[str, Any] | None = None`, passed through.
  - `audit.py`:
    - ask lines: input → `<S> is waiting for your input`; question → `<S> asked you a question`.
    - answer lines: input submit → `Filled in <S>`; question answer → `Answered <S>: <q>: <a>; …`; question skip → `Skipped the question (<S>)`.

- [ ] **Step 1: Write the failing tests.**

```python
async def test_input_step_interrupts_and_submit_merges_values():          # test_graph.py
    # agent a, input i (field depth), agent b; interrupt value == {"kind": "input", "step": "i", "values": {}}
    # resume {"decision": "submit", "values": {"depth": "Low"}} -> final state values == {"depth": "Low"}, b ran
async def test_send_back_onto_input_step_prefills_previous_answer(): ...
    # a, input i, gate g(on_send_back i): after submit + send_back, the new interrupt carries values {"depth": "Low"}
async def test_input_values_reach_later_prompts(tmp_home, fake, project):   # test_runner.py
    # start inputs {"jira": "ABC-1"}; submit {"depth": "Low"}; fake.requests[-1].prompt starts with
    # "Run: T\nInputs:\n- Jira ticket: ABC-1\n- Review depth: Low\n\ndo b"
async def test_step_before_input_sees_only_start_inputs(tmp_home, fake, project): ...
async def test_resubmit_replaces_values_and_old_copies(tmp_home, fake, project):
    # send back onto a files input step, submit a different file: the first copy is gone, prompt lists only the new one
async def test_input_ask_survives_restart(tmp_home, fake, project):
    # open input ask, close runner, new runner.recover(): same ask_id pending, payload["fields"][0]["id"] == "depth"
async def test_state_without_values_builds_the_plain_prompt(): ...
    # Steps.agent with a state dict lacking "values" -> prompt == "Run: T\n\ndo a"
async def test_inputs_folder_is_a_read_only_folder_for_steps(tmp_home, fake, project):
    # with a start file: fake.requests[0].folders has a LinkedFolder access "read", source "Run inputs"
def test_input_and_question_audit_lines(): ...                            # test_audit.py, exact strings above
def test_answer_input_with_bad_values_is_422(api, project): ...           # test_api.py
```

- [ ] **Step 2: Run** `uv run python -m pytest tests/test_graph.py tests/test_runner.py tests/test_audit.py tests/test_api.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** to the Interfaces.
  - The graph adds input nodes like gate nodes (no edges of their own: `Command.goto`).
  - `Runner.answer` sets an input step to `done` on submit, like an approved gate.
  - `Steps._asker` adapts to `decision, extra = await fut`.
- [ ] **Step 4: Run** `uv run python -m pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: input steps pause the run; values reach every later prompt`.

---

### Task 6: Question cards from AskUserQuestion [tier: sonnet]

Wait for the controller's Task 1 result before starting.

**Files:**
- Modify: `src/workbench/providers/base.py`, `providers/claude.py`, `providers/fake.py`, `engine/steps.py` (`_asker`), `engine/runner.py` (`answer`)
- Test: `tests/test_claude_adapter.py`, `tests/test_runner.py`

**Interfaces:**
- Consumes: Task 1's result, and Task 5's kinds and future shape.
- Produces:
  - `@dataclass class QuestionAsk: step_id: str; questions: list[dict]`. `Ask = Callable[[PermissionAsk | FolderAsk | QuestionAsk], Awaitable[Any]]`: it returns a `Decision` for permission and folder asks, and `dict[str, str] | None` (answers, or `None` for skip) for questions.
  - claude.py:
    - `SKIP_MSG` with the Global Constraints text, and `ANSWERS_VIA_INPUT: bool` (Task 1);
    - `async def ask_questions(inp, tool_use_id, ctx) -> dict`: `_decide("ask", "a question for the person running this pipeline")` for `tool_name == "AskUserQuestion"`, else `{}`;
    - `_options(..., question_hook: bool = False)`: when true, the hook joins the PreToolUse list. `run_step` sets it; `follow_up` does not;
    - `make_can_use_tool`: `AskUserQuestion` is checked first. `None` → `PermissionResultDeny(message=SKIP_MSG)`. Answers → `PermissionResultAllow(updated_input={**inp, "answers": answers})`, or with the fallback, `PermissionResultDeny(message="The user answered: " + "; ".join(f"{q}: {a}" ...))`.
  - `FakeProvider`: a `QuestionAsk` in a script is passed to `ask`, and its return value is appended to `self.answers: list`.
  - `Steps._asker`: a `QuestionAsk` opens kind `question` with payload `{"questions": pa.questions}`. It returns `extra if decision == "answer" else None`.
  - `Runner.answer` for `question`/`answer`: `values` must map every `payload["questions"][i]["question"]` to a non-empty string, with no other keys. Otherwise `ValueError` (400).

- [ ] **Step 1: Write the failing tests.**

```python
async def test_question_hook_asks_only_for_ask_user_question(): ...      # test_claude_adapter.py
async def test_question_answer_and_skip_map_to_sdk_results():
    # ask returns {"Colour?": "Blue"} -> Allow with updated_input["answers"] == {"Colour?": "Blue"} (or the fallback Deny text)
    # ask returns None -> Deny(message == SKIP_MSG)
async def test_question_hook_on_run_step_not_follow_up(monkeypatch): ...  # like test_secret_hook_is_on_every_client
async def test_question_card_round_trip(tmp_home, fake, project):        # test_runner.py
    # script a: [QuestionAsk("a", [{"question": "Colour?", "header": "Colour", "options": [...], "multiSelect": True}])]
    # pending kind "question"; answer(..., "answer", values={"Colour?": "Red, Blue"}) -> fake.answers == [{"Colour?": "Red, Blue"}]
async def test_question_skip_returns_none(tmp_home, fake, project): ...
async def test_question_answers_must_cover_every_question(tmp_home, fake, project): ...   # missing and extra key -> ValueError
async def test_question_ask_expires_on_restart_and_step_resumes(tmp_home, fake, project):
    # close with the ask open; recover(): an "answer" event with decision "expired"; the step's resume session is set
async def test_parallel_steps_each_get_their_own_question_card(tmp_home, fake, project): ...
```

- [ ] **Step 2: Run** `uv run python -m pytest tests/test_claude_adapter.py tests/test_runner.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** to the Interfaces.
- [ ] **Step 4: Run** `uv run python -m pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: AskUserQuestion becomes a question card`.

---

### Task 7: Web: field controls and the Start form [tier: sonnet]

**Files:**
- Create: `web/src/fields/Fields.tsx`, `web/src/fields/Fields.test.tsx`
- Modify: `web/src/api.ts`, `web/src/home/ProjectPage.tsx`
- Test: `web/src/home/ProjectPage.test.tsx`

**Interfaces:**
- Consumes: Task 2's field JSON and Task 4's routes.
- Produces (in `Fields.tsx`):
  - `type FieldKind = "text" | "longtext" | "choice" | "multichoice" | "links" | "files" | "yesno"`
  - `type FieldOption = { label: string; description: string | null }`
  - `type FieldJson = { id: string; label: string; kind: FieldKind; required: boolean; help: string | null; default: unknown; options: FieldOption[] }`
  - `type Values = Record<string, unknown>`
  - `initialValues(fields: FieldJson[], prior?: Values): Values`: prior, else default. Choice falls back to `""`, multichoice/links/files to `[]`, yesno to `false`.
  - `missingRequired(fields: FieldJson[], values: Values): string[]`: the labels of required fields with `""`/`[]`/`undefined`.
  - `cleanValues(fields: FieldJson[], values: Values): Values`: drops empty optional values (yesno is kept).
  - `FieldInputs({ fields, values, onChange, pickFiles, idPrefix }: { fields: FieldJson[]; values: Values; onChange: (v: Values) => void; pickFiles: () => Promise<string[]>; idPrefix: string })`. Controls per kind:
    - `text`: `input`; `longtext`: `textarea`; `choice`: `select`; `multichoice`: a checkbox group; `yesno`: a checkbox;
    - `links`: a list with an `Add` button and `Remove` per row;
    - `files`: a `Choose files` button, with picked names (mono) and `Remove` per file.

    `help` is the placeholder. A required label carries `*`, with `aria-required`.
  - api.ts:
    - `pickFiles = () => api<{ paths: string[] }>("/api/pick-files", { method: "POST" }).then(r => r.paths)`;
    - `PipelineInfo.inputs: FieldJson[]`;
    - `startRun` body gains `inputs: Values`.

- [ ] **Step 1: Write the failing tests.**

```tsx
test("each kind renders its control and reports changes", ...)          // Fields.test.tsx
test("files: Choose files appends picked paths, Remove drops one", ...)
test("missingRequired and cleanValues", ...)   // required text "" -> ["Jira ticket"]; optional [] dropped; yesno false kept
test("start form shows the pipeline's inputs and blocks Start until required are filled", ...)  // ProjectPage.test.tsx
test("start sends cleaned inputs and shows a 422 field error", ...)     // startRun called with { ..., inputs: { jira: "ABC-1" } }
```

- [ ] **Step 2: Run** `npm --prefix web test -- --run`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** In ProjectPage, the field values reset when the chosen pipeline changes. A 422's `body.field` puts the error next to that field.
- [ ] **Step 4: Run** `npm --prefix web test -- --run` and `npx --prefix web tsc --noEmit -p web`. Expected: PASS, no type errors.
- [ ] **Step 5: Commit** `feat(web): run inputs on the Start run form`.

---

### Task 8: Web: input and question cards [tier: sonnet]

**Files:**
- Modify: `web/src/run/YourTurn.tsx`, `run/reducer.ts`, `run/useRun.ts`, `run/RunView.tsx` (status line), `shell/alerts.ts`, `home/status.ts`, `web/src/api.ts` (`RunSummary.ask.kind` follows `AskKind`)
- Test: `web/src/run/YourTurn.test.tsx`, `run/reducer.test.ts`, and the alerts/status tests where they exist

**Interfaces:**
- Consumes: `FieldInputs`, `initialValues`, `missingRequired`, `cleanValues`, `pickFiles` (Task 7). Payloads: input `{fields, values}`; question `{questions: [{question, header, options: [{label, description}], multiSelect}]}`.
- Produces:
  - `AskKind` adds `"question" | "input"`. `StepType` adds `"input"`.
  - `Answer = (askId: string, decision: string, note?: string, values?: Values) => unknown`. `useRun.answer` posts `values: values ?? null`.
  - `answerText` cases (these use `d.values`):
    - `question:answer` → `Answered: <values joined "; ">`;
    - `question:skip` → `Skipped the question`;
    - `input:submit` → `Submitted`.
  - Status copy: as in the Global Constraints. RunView: `an agent is asking you a question` / `<step name> is waiting for your input`. Alerts: `{ title: "<name> needs you", sub: "Asking you a question" | "Waiting for your input" }`. Home: `is asking you a question` / `is waiting for your input`.

- [ ] **Step 1: Write the failing tests.**

```tsx
test("input card is titled with the step, prefilled, and submits cleaned values", ...)
  // payload values {depth: "Low"} preselects Low; Submit -> onAnswer(id, "submit", undefined, { depth: "Low" })
test("input card blocks Submit while a required field is empty", ...)
test("question card shows header chips, descriptions and radios or checkboxes", ...)
  // multiSelect question renders checkboxes; single renders radios; "(Recommended)" appears only where the label has it
test("question card needs one answer per question and sends other text", ...)
  // Submit disabled until both answered; checking A and B -> "A, B"; Other + typed "Green" -> "Green"
test("question card Skip sends skip", ...)               // onAnswer(id, "skip")
test("answer texts for question and input", ...)          // reducer.test.ts
```

- [ ] **Step 2: Run** `npm --prefix web test -- --run`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** `InputCard` and `QuestionCard` in YourTurn.tsx, with `Head` kinds `input` and `question`.
  - Question card title: `<agentName> has a question`, or `has <n> questions` for more than one.
  - Other in a multi-select is a checkbox with a text box. Its text joins the labels.
  - Under Skip: `Skip lets the agent go on with its recommended option.`
- [ ] **Step 4: Run** `npm --prefix web test -- --run` and `npx --prefix web tsc --noEmit -p web`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): input and question cards`.

---

### Task 9: Web: station kinds on the map, station card and step panel [tier: sonnet]

**Files:**
- Modify: `web/src/lineMap/layout.ts`, `lineMap/LineMap.tsx`, `lineMap/lineMap.css`, `run/RunView.tsx` (station `sub`, StationCard props), `run/StationCard.tsx`, `run/StepPanel.tsx`, `editor/model.ts` (`toStations` uses `KIND_SUB`)
- Create: `web/src/lineMap/LineMap.test.tsx`
- Test: `web/src/run/StationCard.test.tsx`, `run/StepPanel.test.tsx`

**Interfaces:**
- Produces:
  - `StationIn.type` adds `"input"`.
  - `export const KIND_SUB: Record<StationIn["type"], string> = { agent: "", gate: "Gate", check: "Check", action: "Action", input: "Input" }`. RunView's empty `sub` falls back to it.
  - LineMap shapes:
    - gate: pill (as now);
    - input: rounded square, 28 × 28 with `rx={7}`, halo 38 × 38 with `rx={10}`;
    - the rest: circles.

    The inner mark: agent and gate show the number. Check shows `$`, action an arrow path, input three short form lines. Each glyph is a `<g className="glyph" data-kind=…>` in place of the number text. The `aria-label` keeps `"<no> <name>"`.
  - `StationCard({ step, el, now, asking }: { …; asking?: AskKind })`: `STATE` text is `Asking you a question` when `step.status === "ask" && asking === "question"`. A `Kind` row shows `Agent step | Gate | Check | Action | Input step`. RunView passes the kind of the step's pending ask.
  - `StepPanel`: `KIND.input = "Input step"`. An input step has no transcript tabs (like a gate). Its record shows `Decision`: `Submitted` / `Waiting for you` / `Not reached yet`.

- [ ] **Step 1: Write the failing tests.**

```tsx
test("each kind has its shape and glyph", ...)   // input -> rect.c with rx "7"; check -> text "$"; agent -> text "01"; gate -> rect rx "14"
test("stations show the kind as the sub line when nothing else is there", ...)   // RunView stations or KIND_SUB via toStations
test("station card names the kind and says when it is asking a question", ...)
test("step panel shows an input step's record", ...)
```

- [ ] **Step 2: Run** `npm --prefix web test -- --run`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** The glyph drawings and CSS are the builder's call (spec "Left to the builder"). Glyphs use the number's fill, so the line colour and state colours still apply.
- [ ] **Step 4: Run** `npm --prefix web test -- --run` and `npx --prefix web tsc --noEmit -p web`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): station kinds on the line map, station card and step panel`.

---

### Task 10: Editor: input kind, field lists, Run inputs panel [tier: sonnet]

**Files:**
- Create: `web/src/editor/FieldsEditor.tsx`
- Modify: `web/src/editor/model.ts`, `editor/yaml.ts`, `editor/Inspector.tsx`, `editor/EditorView.tsx`, `editor/editor.css`
- Test: `web/src/editor/model.test.ts`, `editor/yaml.test.ts`, `editor/Inspector.test.tsx`, `editor/EditorView.test.tsx`

**Interfaces:**
- Consumes: `FieldJson` (Task 7), `KIND_SUB` (Task 9), `tests/fixtures/run-inputs.editor.yaml` (Task 2).
- Produces:
  - `Kind` adds `"input"`. `EdNode.fields: FieldJson[]`. `EdModel.inputs: FieldJson[]`. `StepJson.fields?: FieldJson[]`. `PipelineJson.inputs?: FieldJson[]`. `fromPipeline` and `toPipelineJson` carry both.
  - `stages()`: an input node never pairs (like a gate). `setKind(m, key, "input")` sets `par: false` and `back: null`, and gives `fields: [newField(m)]` when the node has none. `DEFAULT_NAME.input = "New input"`. `ADD` gains `["input", "i", "Input"]`.
  - `newField(m: EdModel): FieldJson`: `{ id: <"field", "field-2", … unused anywhere in m>, label: "New field", kind: "text", required: false, help: null, default: null, options: [] }`.
  - `fieldIds(m: EdModel, except?: FieldJson[]): Set<string>`.
  - `toYaml` emits `inputs:` after the `agent:` line when there are some, and `fields:` under input steps, in the fixture's layout:
    - field keys in order id, label, kind, required (only when true), help, default, options;
    - an option is a bare scalar, or a `label:`/`description:` mapping when it has a description.
  - `FieldsEditor({ fields, onChange, taken, idPrefix }: { fields: FieldJson[]; onChange: (f: FieldJson[]) => void; taken: Set<string>; idPrefix: string })`:
    - add, remove, and move up/down;
    - per field: id, label, a kind select, a required checkbox, help;
    - for choice kinds, an options textarea with one label per line (first = recommended). Editing keeps the description of an option whose label is unchanged;
    - a taken id shows `This id is used by another field.`
  - Inspector: `KINDS` adds `["input", "Input"]`. An input node shows `FieldsEditor` (with no prompt, agent or parallel fields), `taken = fieldIds(model, n.fields)`.
  - EditorView: a `<section className="panel" aria-label="Run inputs">` under the Inspector, with heading `Run inputs`, the hint `Fields on the Start run form.`, and a `FieldsEditor` over `model.inputs`.

- [ ] **Step 1: Write the failing tests.**

```ts
test("generates the golden YAML for inputs and input steps", ...)   // toYaml(fromPipeline(fixtureJson)).text === golden (run-inputs)
test("setKind to input unpairs, clears send-back and adds a field", ...)
test("newField ids are unique across the pipeline", ...)            // existing "field" -> "field-2"
test("options textarea keeps descriptions of unchanged labels", ...)
test("inspector edits an input step's fields; Run inputs panel edits pipeline inputs", ...)
test("saving an input step round-trips through the server shape", ...)   // EditorView save posts YAML containing "type: input"
```

  `fixtureJson` for the golden test: `GET pipelines/file`'s `pipeline` JSON for the fixture. Generate it once with a short pytest helper, or write it by hand, and save it as `tests/fixtures/run-inputs.json` next to the YAML.

- [ ] **Step 2: Run** `npm --prefix web test -- --run`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** to the Interfaces.
- [ ] **Step 4: Run** `npm --prefix web test -- --run`, `npx --prefix web tsc --noEmit -p web` and `uv run python -m pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): edit input steps and run inputs`.

---

### Task 11: SDLC pipeline in broker-buddy [tier: haiku]

**Files:**
- Modify: `C:\Users\shivamso\Desktop\codebase\broker-buddy\.claude\pipelines\sdlc.yaml` (a separate repo on branch `jira-board-fixes`). **Do not commit there.** The user commits it.

- [ ] **Step 1: Replace the first three comment lines** with:

```yaml
# SDLC workflow, intake to merge request. Ported from knit-service's .claude/rules/sdlc-workflow.md.
# Start a run with the Jira ticket, links, documents or a request filled in on the Start form. Each step
# is a fresh session, so steps hand work on through files under docs/superpowers/.
```

- [ ] **Step 2: Insert after `agent: claude-code`:**

```yaml
inputs:
  - id: jira
    label: Jira ticket
    kind: text
    help: ABC-123
  - id: links
    label: Confluence pages and links
    kind: links
  - id: docs
    label: Documents
    kind: files
  - id: request
    label: Request
    kind: longtext
    help: Describe it if there's no ticket
```

- [ ] **Step 3: Replace the `intake` prompt** with:

```yaml
    prompt: >-
      The request is in this run's Inputs above. Jira ticket: read it with arbiter jira_read (description,
      acceptance criteria, links, subtasks). Confluence pages and links: confluence_read each Confluence
      page; read other links with WebFetch. Documents: read each copy (they are read-only). Request: use it
      as given. With no inputs at all, the run title is the request: a topic only means confluence_search,
      then read. Then memory_recall the key and its main terms. If arbiter or agentmemory tools are missing,
      say so once and continue. Write the result to docs/superpowers/intake/<KEY>.md (<KEY> = the Jira key,
      or a date-slug of the title): the request, acceptance criteria, links, documents and what memory
      recalled. Write no code.
```

- [ ] **Step 4: In the `design` prompt,** replace `Nobody can answer questions during this step: for each open question pick the option you recommend, and list it under "Decisions to confirm" with 1-3 alternatives.` with `For an open question you can't settle from the intake, ask with AskUserQuestion (recommended option first, labelled "(Recommended)"). List every decision under "Decisions to confirm" in the spec, with 1-3 alternatives.`

- [ ] **Step 5: Insert before the `review` step:**

```yaml
  - id: review-depth
    name: Review depth
    type: input
    fields:
      - id: depth
        label: Review depth
        kind: choice
        required: true
        default: Medium
        options:
          - label: Medium
            description: The usual branch review
          - label: Low
            description: Fast, fewer findings
          - label: High
            description: Deepest review, takes longest
          - label: Skip
            description: No review, straight to the release draft
```

- [ ] **Step 6: Replace the first sentence of the `review` prompt** (`Run /branch-review at medium depth against master (do not ask for the depth).`) with `Run /branch-review against master at the Review depth in this run's Inputs (Low, Medium or High); do not ask for the depth. If the depth is Skip, do no review and go straight to the release draft below.`

- [ ] **Step 7: Check it loads.** Run `uv run python -c "from workbench.pipeline import load_pipeline, all_fields; p = load_pipeline(r'C:\Users\shivamso\Desktop\codebase\broker-buddy\.claude\pipelines\sdlc.yaml'); print([f.id for f in all_fields(p)])"` from the workbench repo. Expected: `['jira', 'links', 'docs', 'request', 'depth']`. Also run `git -C C:/Users/shivamso/Desktop/codebase/broker-buddy status --short`. Expected: only `.claude/pipelines/sdlc.yaml` modified.

---

### Task 12: End-to-end check and README [tier: sonnet]

**Files:**
- Modify: `README.md`. Add a "Run inputs and questions" section of 8 lines or fewer that says:
  - what `inputs:` and `type: input` are;
  - that files are copied into `~/.workbench/runs/<id>/inputs` and are read-only for Claude Code steps, while Copilot can write there and Codex reads them through its sandbox;
  - that Claude Code questions show as cards, and Codex and Copilot can't ask;
  - that plugin skills work in Claude Code steps (as Task 1 found).

- [ ] **Step 1: Run** `uv run python -m pytest -q`, `npm --prefix web test -- --run`, `npx --prefix web tsc --noEmit -p web` and `npm --prefix web run build`. Expected: all green.
- [ ] **Step 2: Check it by eye** in the desktop app's browser pane, with the demo (`WORKBENCH_FAKE=1 uv run workbench tests/fixtures/demo-project --no-browser --port 4567` and `npm --prefix web run dev`). Copy `tests/fixtures/run-inputs.editor.yaml` into the demo project's `.claude/pipelines/`. Then:
  1. The Start form shows the four inputs. `Choose files` opens the native dialog. A picked file's name shows in mono.
  2. Start. The map shows the input station as a rounded square with form lines, sub `Input`. At it, the Your turn card is titled `Review depth`, with Medium preselected. Submit. The next step's Instructions/transcript prompt starts with the `Inputs:` block.
  3. Edit the pipeline: add an Input station and a Run inputs field, save, reopen. Both are kept.
  4. Phone width (`resize_window` 390 × 844, light and dark): the Start form and both cards don't scroll sideways. Reset to desktop.

  Restore the fixture (`git checkout -- tests/fixtures/demo-project`, and delete the copied file) and stop every server you started.
- [ ] **Step 3: Commit** `docs: run inputs and questions in the README`.

---

### Task 13: Whole-branch review [tier: opus]

- [ ] **Step 1:** Use superpowers:requesting-code-review on `main..feat/run-inputs`. Brief the reviewer with this plan, the spec (with its settled items) and the Review Focus list. Ask them to check in particular:
  - **Trust:** only picker paths (and Run again's own copies) are ever copied, and nothing is copied before validation passes.
  - **Anti-goals:** every value reaches later prompts; a question card can always be answered (Other present, multi-select drawn as checkboxes); steps can't write the copies.
  - **Questions:** `AskUserQuestion` always becomes a card, even with an allow rule, and follow-ups never open one.
  - **Restart:** input asks re-open, question asks expire, and old checkpoints and old DBs work.
- [ ] **Step 2:** Fix what the review finds, with tests, and commit each fix. Re-run the Task 12 Step 1 commands.
- [ ] **Step 3:** Use superpowers:finishing-a-development-branch to offer merging `feat/run-inputs` into `main`. Do not merge without the user's go-ahead. Remind the user that broker-buddy's `sdlc.yaml` is edited but not committed.

---

## Later plans

- Deleting runs, which should also remove `<home>/runs/<id>/` (settled item 6's cleanup has nothing to hook yet).
- Codex and Copilot questions (with their ACP permission work).
