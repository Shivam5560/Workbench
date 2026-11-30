# Workbench Pipeline Editor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A developer opens any pipeline of a project, or creates a new one. They edit it on the line map: add, insert, remove and retype stations; set the agent, instructions, check command and send-back target; and make a station run in parallel. They watch the YAML being written live beside the map, then save it to `<agent dir>/pipelines/<name>.yaml` (D11).

**Architecture:**
- The browser holds an editor model: a flat list of nodes, like the prototype's `EM`.
- One pure TypeScript generator turns the model into YAML text plus a line→station map. That text is what the user sees and exactly what is saved.
- The server never re-serialises. It parses the posted YAML with the same pydantic rules as `load_pipeline`, checks the target path and that the file hasn't changed on disk since it was opened (a sha256 etag), then writes the text verbatim.
- One golden fixture pins both ends: the generator must reproduce it byte for byte, and the server must load it to the same pipeline as `tests/fixtures/jira-to-mr.yaml`.

**Tech Stack:**
- Existing: FastAPI and pydantic (`src/workbench`); React 18, TypeScript, Vite and Vitest (`web/`).
- New dev dependency only: `yaml` (npm), used in round-trip tests, never at runtime.

**Spec:**
- `docs/spec/2026-11-26-pipeline-workbench-design.md`: D11, D12 (agent per step), D7a/D7b (pipeline folders), and "YAML keys used".
- `docs/spec/design/line-map.html`: the approved prototype's editor. That is the `data-v="ed"` markup, `EM`, `stages`, `layoutEM`, `drawEditor`, `insertAfter`, `yid`, `drawYAML`, `drawInsp`, the inspector handlers, and the `.plus`/`.yaml`/`.insp`/`.edbody` CSS.
- `docs/spec/DESIGN.md` and `docs/spec/PRODUCT.md`.
- Plan 1, `docs/superpowers/plans/2026-11-26-workbench-walking-skeleton.md`, for everything already built.

## Global Constraints

- Plan 1's Global Constraints still hold. In particular:
  - `/api` needs the `X-Workbench-Token` and a local `Host`;
  - pipelines live only in `<project>/.claude/pipelines/`, `.codex/pipelines/` or `.github/pipelines/` (`AGENT_DIRS`), never `.claude/workflows/`;
  - the pipelines folder is created on first save;
  - nothing else is written into a project.
- The YAML shown is the YAML saved. The server writes the posted text verbatim (UTF-8, `\n` line endings) after it validates. There is no second serialiser.
- Schema rules are Plan 1's `pipeline.py`:
  - step id pattern `^[A-Za-z0-9][A-Za-z0-9._-]*$`, with no `__`;
  - `extra="forbid"`;
  - agent and action steps need a `prompt`, and a check needs `run`;
  - `on_send_back` points to an earlier step;
  - a parallel group has at least 2 steps and no gate.

  The editor never emits YAML that breaks these, except for empty required text, which the server reports.
- A step id is the slug of its name, as the prototype's `yid()` makes it: lowercase, each run of `[^a-z0-9]` becomes `-`, and leading and trailing `-` are trimmed. An empty slug becomes `step`. Duplicates get `-2`, `-3` and so on, in station order.
- A parallel group is a pair: the station marked "Run at the same time as the station before" joins the one before it, as the prototype's `stages()` does. The first station and gates can't be parallel.
- Copy comes from the prototype:
  - header buttons: "Save pipeline", "Discard changes"; save chip: "Saved", "Unsaved changes", "Saved to <dir>/pipelines/";
  - tool row: "Add a station", with "Agent step", "Gate", "Check" and "Action", and the hint "Click a station to edit it · + inserts one";
  - YAML panel: title "YAML", note "Written as you edit";
  - empty inspector: "Select a station on the map to edit it.";
  - inspector fields and help: "Name", "Type", "Agent", "Project default (<agent>)", "Instructions" with placeholder "What should the agent do? A slash command like /code-review works too.", "Command", "Passes when the command exits with 0.", "If you send it back, go to";
  - inspector checkbox: "Run at the same time as the station before" with "Both must finish before the line continues."; button: "Remove station";
  - default names for new stations: "New agent step", "New gate", "New check", "New action"; a new check's command is `npm test`.

  One deliberate change to the copy: the send-back option is "Nowhere (this gate can only approve)", not the prototype's "Nowhere (reject ends the run)". Plan 1 hides Send back on gates without a target.
- DESIGN.md rules apply:
  - red only for "your turn". The editor has no asks, so it uses no red;
  - unsaved state is ink, not red. The prototype's red "Unsaved changes" breaks this rule and is not copied;
  - JetBrains Mono for YAML and commands only;
  - one easing `cubic-bezier(.16,1,.3,1)`;
  - `prefers-reduced-motion` turns off the YAML line flash.
- Linked folders and the agent installed-check UI belong to Plan 4. The editor keeps a step's loaded `linked_folders` unchanged and shows no control for them. The agent select lists the three agents and marks each one `available` is false for with " (not set up yet)".

## Review Focus

1. **The pipeline file changes on disk (hand edit, `git pull`) while the editor is open.** Save is refused with "This file changed on disk since you opened it." The edits stay in the editor, and nothing is overwritten. *(Task 1: `test_save_conflict_when_changed_on_disk`. Task 4: `shows conflict and keeps edits`)*
2. **Instructions or commands contain YAML-special text**: `: `, ` #`, quotes, a leading `-`, `*`, `&`, `!` or `@`, the words `yes`/`no`/`true`/`null`, numbers, trailing spaces, or several lines. The saved YAML loads back to exactly the same text. *(Task 2: `round-trips YAML-special strings`)*
3. **Two stations get the same name, or a name with no letters ("???").** Save still works, the ids are unique and valid, and send-back targets follow the renamed ids. *(Task 2: `dedupes and repairs ids`)*
4. **Deleting a station that a gate sends back to, retyping a parallel station as a gate, or deleting the first station of a pair.** The YAML stays valid: the send-back becomes "Nowhere", and parallel flags that no longer make sense are cleared. *(Task 2: `edits keep the model valid`)*
5. **Leaving the editor with unsaved changes, by navigating in the app or closing the tab.** The person is asked before the changes are lost. *(Task 4: `guards unsaved changes`)*

---

## File Structure

```
src/workbench/
  pipeline.py        # + parse_pipeline_text(text, path) (load_pipeline delegates to it), slugify_filename(name)
  api.py             # + GET pipeline file, PUT pipeline, GET /api/agents
tests/
  test_pipeline_save_api.py
  fixtures/jira-to-mr.editor.yaml   # golden: exactly what the editor generates for the fixture pipeline
  fixtures/jira-to-mr.json          # the pipeline as GET .../pipelines/file returns it
web/src/
  editor/model.ts          # EdNode/EdModel, fromPipeline, stages, toStations, ops (pure)
  editor/yaml.ts           # toYaml(model, file) -> {text, lines} (pure)
  editor/Inspector.tsx     # station settings panel
  editor/YamlPane.tsx      # YAML panel with line highlight + flash
  editor/EditorView.tsx    # header, tool row, map, YAML, inspector, save/discard/guard
  editor/editor.css
  lineMap/LineMap.tsx      # + edit mode (plus buttons, sel, ink loops)
  api.ts                   # + getPipelineFile, savePipeline, getAgents
  home/OpenProject.tsx     # + "Edit" per pipeline, "Create a pipeline"
  App.tsx                  # + "ed" view
```

---

### Task 1: Pipeline file read/save API

**Files:**
- Modify: `src/workbench/pipeline.py`, `src/workbench/api.py`
- Create: `tests/test_pipeline_save_api.py`, `tests/fixtures/jira-to-mr.editor.yaml`, `tests/fixtures/jira-to-mr.json`

**Interfaces:**
- Consumes: `load_pipeline`, `list_pipelines`, `AGENT_DIRS`, `Pipeline`, `PipelineError`, and `api._rel`/`project_path` (Plan 1).
- Produces:
  - `pipeline.parse_pipeline_text(text: str, path: Path) -> Pipeline`. It raises `PipelineError` with the line, exactly as `load_pipeline` does, and `load_pipeline` becomes read + `parse_pipeline_text`.
  - `pipeline.slugify_filename(name: str) -> str`. It gives the slug rule from Global Constraints plus `.yaml`, and `"pipeline.yaml"` when the slug is empty.
  - `GET /api/projects/{key}/pipelines/file?path=<rel>` → `{file, yaml, etag, pipeline}`.
    - `etag` is the sha256 hex of the file bytes.
    - `pipeline` is `{name, default, agent, steps}`. `steps` is a list of items; an item is either a step `{id, name, type, agent, prompt, run, on_send_back, linked_folders}` (null for unset) or `{parallel: [step, step]}`.
    - It returns 404 for a missing file, and 422 `{error, line, yaml}` (yaml = the raw file text) for an invalid one, which the editor shows read-only (Task 4).
  - `PUT /api/projects/{key}/pipelines` with body `{file: str | null, yaml: str, etag: str | null}` → `{file, etag}`.
  - `GET /api/agents` → `[{name: AgentName, label, available: bool, reason: str}]`, in the order claude-code, codex, github-copilot. The labels are "Claude Code", "Codex" and "GitHub Copilot". `available` is true only when the agent is wired in `runner.providers` and its `available()` is true.
- PUT rules, in order:
  1. Parse `yaml` with `parse_pipeline_text`. On failure, return 422 `{error: message, line}`.
  2. With `file` set:
     - it must resolve inside `project / AGENT_DIRS[x] / "pipelines"` for some `x`, end in `.yaml`, and exist, otherwise 400;
     - the parsed `agent`'s dir must be that `x`, otherwise 422 "agent does not match the folder";
     - the current sha256 must equal `etag`, otherwise 409 `{error: "This file changed on disk since you opened it."}`.
  3. With `file` null: the target is `project / AGENT_DIRS[agent] / "pipelines" / slugify_filename(name)`. If the target exists, return 409 `{error: "A pipeline named <file> already exists."}`. Create the folder if needed.
  4. Write the bytes `yaml.encode("utf-8")` with `\r\n` normalised to `\n`. Return the project-relative forward-slash `file` and the new etag.

- [ ] **Step 1: Write the golden fixtures.** Write `jira-to-mr.editor.yaml` in the prototype's `drawYAML()` layout:
  - the first line is `# .claude/pipelines/jira-to-mr.yaml`;
  - `agent: claude-code   # project default; steps may override`;
  - steps are indented two spaces as `  - id: …`, and a parallel group is `  - parallel:` with its steps at six spaces;
  - key order is `id, name, type, agent, prompt, run, approver, on_send_back, linked_folders`, and keys left unset are omitted;
  - `linked_folders` is flow style: `[broker-frontend]`.

  Then write `jira-to-mr.json` with exactly what the GET returns for the fixture pipeline.
- [ ] **Step 2: Write failing tests**

```python
def test_editor_golden_loads_to_same_pipeline():
    assert load_pipeline(FX / "jira-to-mr.editor.yaml") == load_pipeline(FX / "jira-to-mr.yaml")

def test_get_pipeline_file_returns_model_and_etag(api, project):     # project has .claude/pipelines/jira-to-mr.yaml
    r = api.get(f"/api/projects/{key}/pipelines/file", params={"path": ".claude/pipelines/jira-to-mr.yaml"}).json()
    assert r["pipeline"] == json.loads((FX / "jira-to-mr.json").read_text()) and len(r["etag"]) == 64

def test_save_existing_writes_verbatim(api, project): ...        # PUT with GET's etag and the editor golden → file bytes == golden, new etag returned
def test_save_conflict_when_changed_on_disk(api, project):
    g = api.get(...).json(); (project / ".claude/pipelines/jira-to-mr.yaml").write_text(g["yaml"] + "\n# edited\n")
    r = api.put(f"/api/projects/{key}/pipelines", json={"file": g["file"], "yaml": g["yaml"], "etag": g["etag"]})
    assert r.status_code == 409 and r.json()["error"] == "This file changed on disk since you opened it."
def test_save_new_creates_folder_and_refuses_overwrite(api, tmp_project): ...  # first PUT file=null → 200, `.codex/pipelines/review-only.yaml` when agent is codex; second → 409
def test_save_invalid_yaml_is_422_with_line(api, project): ...   # check without run → 422, line points at that step
@pytest.mark.parametrize("bad", ["../x.yaml", ".claude/workflows/a.yaml", "src/a.yaml", ".claude/pipelines/a.txt", "C:/Windows/a.yaml"])
def test_save_rejects_paths_outside_pipeline_dirs(api, project, bad): ...   # 400, nothing written
def test_agents_lists_three_with_availability(api): ...          # fake services: claude-code available, codex/github-copilot not, reason "not set up yet"
```

- [ ] **Step 3: Run** `uv run pytest tests/test_pipeline_save_api.py -q`. Expected: FAIL (routes missing).
- [ ] **Step 4: Implement** the interfaces above. Do the etag check and the write under one `threading.Lock` held for each project path. The routes are sync `def`, running in the threadpool.
- [ ] **Step 5: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 6: Commit** `feat: read and save pipeline files with etag conflict check`

---

### Task 2: Editor model and YAML generator (pure TS)

**Files:**
- Create: `web/src/editor/model.ts`, `web/src/editor/yaml.ts`, `web/src/editor/model.test.ts`, `web/src/editor/yaml.test.ts`
- Modify: `web/package.json` (devDependency `yaml`)

**Interfaces:**
- Consumes: the `pipeline` JSON shape from Task 1; `StationIn` from `lineMap/layout.ts`.
- Produces:
  - `type Kind = "agent" | "gate" | "check" | "action"`.
  - `type AgentName = "claude-code" | "codex" | "github-copilot"`.
  - `type EdNode = { key: string; name: string; kind: Kind; agent: AgentName | null; prompt: string; run: string; back: string | null; par: boolean; linkedFolders: string[] }`.
    - `key` is a stable client-side identity, `"n1"`, `"n2"` and so on. It is never written.
    - `back` is a node `key`.
  - `type EdModel = { name: string; isDefault: boolean; agent: AgentName; nodes: EdNode[] }`.
  - `fromPipeline(p: PipelineJson): EdModel`.
  - `blankModel(): EdModel`. It has name "New pipeline", isDefault false, agent "claude-code", and one node "New agent step".
  - `stages(m): EdNode[][]`, which matches the prototype's `stages()`.
  - `stepIds(m): Record<string, string>` (key → id), following the slug and dedupe rule.
  - `toStations(m): StationIn[]`. Every `state` is `"wait"`. `sub` is the agent label for agent nodes, or "Gate", "Check" or "Action". `backTo` and `parallelGroup` come from the stages.
  - `insertAfter(m, key | null, kind): {model, key}`. It inserts after `key`, or at the end when `key` is null. New gates send back to the station before them.
  - `removeNode(m, key): {model, select: string | null}`. Gates that sent back to the node get `back = null`. If the node was the first of a pair, the next node's `par` is cleared. The selection moves to the next node, or else the previous one.
  - `setKind(m, key, kind): EdModel`. A gate clears `par`, and sets `back` to the station before when `back` is null. Leaving gate clears `back`. A new check gets `run = "npm test"` if it is empty.
  - `updateNode(m, key, patch: Partial<EdNode>): EdModel`.
  - `toPipelineJson(m)`, used only in tests.
  - All of these are pure: each returns a new model.
  - `toYaml(m, file: string): { text: string; lines: { text: string; key: string | null }[] }`. It emits the Task 1 golden layout. `key` tags every line that belongs to a station, including the `- parallel:` line, which gets the first node of its pair.
- Scalar rule: a string is written plain only if all of these hold:
  - it matches `^[A-Za-z0-9/][A-Za-z0-9 ._/()',-]*$`;
  - it has no trailing space;
  - it isn't a YAML 1.1 bool or null word (case-insensitive `y|n|yes|no|true|false|on|off|null|~`);
  - it isn't numeric.

  Otherwise it is written as `JSON.stringify(s)`, because a JSON string is a valid YAML double-quoted scalar. Empty required text is written as `""` so the server reports it.

- [ ] **Step 1: Write failing tests**

```ts
test("generates the golden YAML for the fixture pipeline", () => {
  const golden = readFileSync("../tests/fixtures/jira-to-mr.editor.yaml", "utf8")
  expect(toYaml(fromPipeline(fixtureJson), ".claude/pipelines/jira-to-mr.yaml").text).toBe(golden)
})
test("round-trips YAML-special strings", () => {
  for (const s of ["a: b", "x #y", "\"q\"", "'q'", "- lead", "*star", "&a", "!t", "@x", "yes", "No", "true", "null", "12", "1e3", "trail ", "two\nlines", "tab\there", "ünïcode"]) {
    const m = updateNode(blankModel(), "n1", { prompt: s })
    expect(parse(toYaml(m, "f.yaml").text).steps[0].prompt).toBe(s)       // parse from the `yaml` package
  }
})
test("dedupes and repairs ids", () => { ... })        // names "Review","Review","???" → ids review, review-2, step; a gate whose back is the 2nd → on_send_back: review-2
test("edits keep the model valid", () => { ... })     // remove a back target → back null, YAML has no on_send_back; setKind(par node,"gate") → par false; remove first of a pair → partner par false
test("parallel pair emits a parallel block and tags lines", () => { ... })  // lines with key "n6"/"n7" include "  - parallel:"
test("stations for the line map", () => { ... })      // toStations(fixture): 11 stations, sign-off backTo implement, implement/write-tests same parallelGroup
```

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement** `model.ts` and `yaml.ts`. `yaml.ts` hand-emits lines in the fixed key order. It must not import the `yaml` package; that package is used only by the tests.
- [ ] **Step 4: Run** `npm --prefix web test` and `npx --prefix web tsc --noEmit -p web`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): pipeline editor model and live YAML generator`

---

### Task 3: Line map edit mode and inspector

**Files:**
- Modify: `web/src/lineMap/LineMap.tsx`, `web/src/lineMap/lineMap.css`
- Create: `web/src/editor/Inspector.tsx`, `web/src/editor/editor.css`, `web/src/editor/Inspector.test.tsx`

**Interfaces:**
- Consumes: Task 2 (`EdModel`, `EdNode`, ops, `toStations`, `stages`); `GET /api/agents` shape `[{name, label, available, reason}]`.
- Produces:
  - `LineMap` gains an optional prop `edit?: { onInsert: (afterStage: number) => void }`. In edit mode:
    - every station renders with the prototype's `stn edit` class, plus `sel` on the selected one;
    - a `.plus` button sits between each pair of adjacent stages at `cy=186`, as in the prototype, with aria-label "Insert a station";
    - send-back loops are drawn in `--ink3` at opacity .7 instead of the run colours;
    - nothing pings or animates.

    With no `edit`, rendering is unchanged, and Plan 1's LineMap tests stay green.
  - `<Inspector model selectedKey agents onChange(model) onSelect(key | null) />` copies the prototype's `drawInsp()` fields, conditions and copy:
    - The header is "Station <no>", with the kind label on the right.
    - The Type segmented buttons use `aria-pressed`.
    - The Agent select shows only for agent nodes. Its first option is "Project default (<label of model.agent>)", and agents with `available` false are labelled "<label> (not set up yet)".
    - Instructions show for agent and action nodes, and Command (mono) for checks.
    - "If you send it back, go to" shows for gates. It lists only earlier stations as "<no> <name>", with the first option "Nowhere (this gate can only approve)".
    - The parallel checkbox appears only when the node is not the first station, is not a gate, and the station before is not a gate and not already part of a pair.
    - "Remove station" is disabled when it is the only station.

- [ ] **Step 1: Write failing tests**

```ts
test("gate shows only earlier stations as send-back targets", () => { ... })   // select sign-off → options: Nowhere…, 01 Fetch ticket … 09 Code review; not 11 Open MR
test("agent select marks agents that are not set up", () => { ... })          // "Codex (not set up yet)"
test("parallel option hidden for first station and gates", () => { ... })
test("typing in Instructions calls onChange with the new prompt", () => { ... })
test("edit mode draws a plus between each stage and no plus in run mode", () => { ... })  // fixture: 10 stages → 9 plus buttons
```

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement.** Port the prototype's `.insp`, `.fld`, `.segs`, `.check`, `.danger`, `.plus` and `.toolrow .add` CSS into `editor.css` and `lineMap.css`, with token values from DESIGN.md.
- [ ] **Step 4: Run** the tests and `tsc`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): line map edit mode and station inspector`

---

### Task 4: Editor screen, save, and wiring

**Files:**
- Create: `web/src/editor/EditorView.tsx`, `web/src/editor/YamlPane.tsx`, `web/src/editor/EditorView.test.tsx`
- Modify: `web/src/api.ts`, `web/src/App.tsx`, `web/src/home/OpenProject.tsx`

**Interfaces:**
- Consumes: Tasks 1–3; `Shell` view `"ed"` (already in `View`).
- Produces:
  - In `api.ts`:
    - `getPipelineFile(key, path)`.
    - `savePipeline(key, {file, yaml, etag})`. On a 409 or 422 it throws `ApiError` with `status`, `message` and `line`. Read `api.ts` first: if it already has an error type, extend it rather than adding one.
    - `getAgents()`.
  - `<EditorView projectKey file /* null for new */ lineColor onDirtyChange onClose />`.
- Screen layout, copied from the prototype's `data-v="ed"` markup:
  - **Header:**
    - crumbs "<project> / Pipelines / <file name or 'New pipeline'>";
    - an editable title, the pipeline name, as an input styled like the prototype's `h2`;
    - a "Default pipeline" chip when `isDefault`, with a toggle in the header to set or unset it;
    - the save-state chip and the buttons "Discard changes" and "Save pipeline".
  - **Map card:** the tool row, and `LineMap` in edit mode. An "Add a station" button inserts after the selected station, or at the end when none is selected. A `+` inserts an agent step after the last station of that stage.
  - **YAML panel:**
    - the path is `file`, or for a new pipeline `<AGENT_DIRS[agent]>/pipelines/<slug>.yaml`;
    - lines carry line numbers, and the selected station's lines are highlighted;
    - after an edit, the edited station's lines flash once, and the pane scrolls them into view.
  - **Inspector:** as in Task 3.
- Behaviour:
  - Dirty means `toYaml(model).text` differs from the text last loaded or saved.
  - Save sends `{file, yaml: text, etag}`.
    - On 200: the chip reads "Saved to <dir>/pipelines/", `file` and `etag` are stored, and dirty is false.
    - On 409: the chip shows the server's error, the edits are kept, and the buttons are "Discard changes" (reload from disk) and "Save pipeline". No silent overwrite.
    - On 422: show the error. When `line` is given, highlight that YAML line, and select its station if the line belongs to one.
  - Discard reloads the file, or the blank model for a new pipeline.
  - A file that fails to load (422) opens a read-only view: its raw YAML (the 422 response's `yaml` field) and the message.
  - Unsaved guard:
    - `beforeunload` is registered while dirty;
    - in-app navigation while dirty shows an inline bar, "You have unsaved changes." with buttons "Discard changes" and "Keep editing". `App` asks `EditorView` through `onDirtyChange` before switching view.
  - `OpenProject`:
    - each pipeline row gets an "Edit" button;
    - a project with no pipelines shows "Create a pipeline", and there is always a "New pipeline" link under the list;
    - both open `EditorView`;
    - after a save the pipeline list reloads.

- [ ] **Step 1: Write failing tests** (mock `fetch`)

```ts
test("editing a station updates the YAML and marks unsaved", async () => { ... })      // type in Instructions → YAML line contains it; chip "Unsaved changes"
test("save posts the visible YAML and shows saved", async () => { ... })               // PUT body.yaml === YamlPane text; chip "Saved to .claude/pipelines/"
test("shows conflict and keeps edits", async () => { ... })                            // PUT 409 → "This file changed on disk since you opened it." visible; edited prompt still in inspector
test("422 highlights the reported line", async () => { ... })
test("guards unsaved changes", async () => { ... })                                     // dirty → onDirtyChange(true); beforeunload handler registered; App nav shows "You have unsaved changes."
```

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm --prefix web test`, `tsc` and `uv run pytest -q`. Expected: PASS. Then do the end-to-end check by eye in the desktop app's browser pane. Run `WORKBENCH_FAKE=1 uv run workbench --no-browser --port 4567` against `tests/fixtures/demo-project`, with the Vite dev server, and then:
  1. Open "Jira to MR" in the editor. The map and YAML should match the prototype.
  2. Insert a gate with `+`, rename it, set its send-back target and watch the YAML.
  3. Save, and check the file on disk matches the YAML pane.
  4. Edit the file on disk, then save again in the editor. Expect the conflict message.
  5. Create a new pipeline and save it. It appears in the list and can be started.
  6. Check dark mode and the 1180px layout.

  Restore the demo fixture afterwards with `git checkout -- tests/fixtures/demo-project`. Stop every server you started.
- [ ] **Step 5: Commit** `feat(web): pipeline editor screen with live YAML and save`

---

## Later plans (unchanged)

- Plan 3 – Home, history and audit (D14, D15).
- Plan 4 – Agents and settings: the project agent picker, Codex and Copilot providers, and linked folders with their editor control (D12, D13).
- Plan 5 – Polish, including glob-form secret names.
