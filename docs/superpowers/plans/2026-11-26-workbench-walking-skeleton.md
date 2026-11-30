# Workbench Walking Skeleton Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A developer runs `workbench` from any terminal and gets a browser tab with a working run view. In that tab they open a project folder and start a pipeline from its YAML. They watch Claude Code work on the line map, answer permission and gate cards, message the running step, and resume after a restart.

**Architecture:** A Python FastAPI server binds to 127.0.0.1 and serves a built React app. Each pipeline YAML is compiled into a LangGraph `StateGraph`:
- agent and action steps call a provider (Claude Code via the Agent SDK);
- gates and failed checks use `interrupt()`;
- state is checkpointed to SQLite in `~/.workbench`.

Permission asks are bridged from the SDK's `can_use_tool` callback to the UI through an in-process ask registry. Live updates reach the UI over SSE. Runs are isolated per *run slot*: the folder when there is no git, otherwise the branch, with a git worktree per non-current branch.

**Tech Stack:**
- Backend: Python 3.12+, uv, FastAPI, uvicorn, sse-starlette, pydantic v2, PyYAML (ruamel not needed), `langgraph`, `langgraph-checkpoint-sqlite` (`AsyncSqliteSaver`), `claude-agent-sdk`, pytest, pytest-asyncio, httpx.
- Frontend: React 18, TypeScript, Vite, Vitest, Testing Library, `@fontsource/albert-sans`, `@fontsource/jetbrains-mono`.

**Spec:**
- `2026-11-26-pipeline-workbench-design.md` (decisions D1–D20 and §5–§6);
- `PRODUCT.md`;
- `DESIGN.md` (tokens and named rules);
- `design/line-map.html` (the approved prototype: copy layout, copy text and interactions from it).

## Global Constraints

- New repo named `workbench` (placeholder name, D6, Q7). Python package `workbench` under `src/workbench`. The console script `workbench` maps to `workbench.cli:main`.
- Python `>=3.12`. Install with `uv tool install .` (D18). Windows is the primary platform: use `pathlib` everywhere, never `shell=True` with interpolated strings, and test paths that contain spaces.
- The server binds `127.0.0.1` only. Every `/api` request needs header `X-Workbench-Token` equal to the per-launch token, and a `Host` of `127.0.0.1:<port>` or `localhost:<port>`.
- App home is `~/.workbench` (override with env `WORKBENCH_HOME`). It holds `workbench.sqlite`, `checkpoints.sqlite`, `transcripts/` and `worktrees/` (D17). Nothing is written into a project except `.claude/settings.local.json` on "always allow", and pipelines on save.
- Pipelines are read from `<project>/.claude/pipelines/*.yaml`, `<project>/.codex/pipelines/*.yaml` and `<project>/.github/pipelines/*.yaml`. Never `.claude/workflows/` (D7a). The folder is created on first save (D7b).
- `.git` and `.claude` are both optional in a project (§5).
- Never read or log secrets. Agents are denied any path matching `.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa*` or `*.pfx` without the user being asked. All event and transcript text passes through `redact()` before it is stored (§5 Security).
- One active run per run slot. Slot key `dir:<resolved path>` without git, `git:<repo key>:<branch>` with git (D16).
- Checkpoint state holds ids, statuses, decisions and paths only. Transcripts go to gzip files and audit events to the `events` table. There is no concat-appended `events` field in graph state (§6).
- Budget default is `5.00` USD per run. The run pauses with a "budget" ask before an agent step starts when the spent total is at least the budget.
- Claude steps load project settings: `setting_sources=["user","project","local"]`, `cwd` set to the slot folder. Gated tools are never put in `allowed_tools`.
- UI tokens, type and rules come from `DESIGN.md`:
  - signal red only for "your turn";
  - one line colour per project from the ordered set sky `#0A85B8`, green `#0B9A5C`, orange `#F39700`, brown `#9C5E31`;
  - Albert Sans with tabular figures; JetBrains Mono only for literals;
  - fonts self-hosted;
  - one easing `cubic-bezier(.16,1,.3,1)`;
  - no blinking lamps;
  - `prefers-reduced-motion` turns motion off;
  - at a container width of 1180px or less, the sidebar becomes a 64px rail and Your turn sits above the transcript.
- Copy strings come from the prototype, for example "Your turn", "What the agents are doing", "Nothing needs you right now", "Allow once", "Always allow", "Don't allow", "Approve and open MR", "Send back".

## Review Focus

1. **The server restarts or the tab closes while a gate or permission ask is pending.** After restart the run shows the same ask, and nothing is auto-answered or auto-denied. *(Task 8: `test_recover_republishes_pending_gate`, `test_restart_during_permission_reruns_step_with_resume`)*
2. **A hand-edited pipeline YAML is invalid.** The API returns 422 naming the file, line and problem. The other pipelines in the project still list. *(Task 2: `test_invalid_yaml_reports_line`. Task 9: `test_list_pipelines_skips_broken_file`)*
3. **Another website open in the same browser calls the local API.** It is refused without the token or with a foreign `Host`. *(Task 1: `test_api_requires_token`, `test_api_rejects_foreign_host`)*
4. **An agent reaches for `.env` or a key file, or a tool prints a secret.** The read is denied without asking, and the secret never reaches SQLite or a transcript file. *(Task 3: `test_redacts_common_secrets`. Task 6: `test_secret_path_denied_without_ask`)*
5. **Someone starts a second run on the same branch or the same non-git folder.** It queues with a position and starts when the first ends. A run on a different branch starts at once in its own worktree, including when the project path has spaces. *(Task 4: `test_same_slot_queues`, `test_other_branch_gets_worktree`. Task 8: `test_queued_run_starts_after_first_finishes`)*

---

## File Structure

```
workbench/
  pyproject.toml                    # package, deps, console script, static files included
  README.md                         # install (uv tool install .) and run
  src/workbench/
    cli.py                          # `workbench [PATH] [--port N] [--no-browser]`
    paths.py                        # app_home(), project_key()
    security.py                     # launch token, Host check, secret-path test, redact()
    pipeline.py                     # YAML schema, load/save/validate, station numbering
    store.py                        # SQLite runs/events + gzip transcripts
    slots.py                        # run slots: folder or branch worktree; SlotLocks queue
    settings_local.py               # add "always allow" rules to .claude/settings.local.json
    providers/base.py               # Provider protocol + event/result dataclasses
    providers/fake.py               # scripted provider for tests
    providers/claude.py             # Claude Agent SDK adapter
    engine/state.py                 # RunState TypedDict
    engine/graph.py                 # compile Pipeline -> StateGraph
    engine/asks.py                  # AskRegistry: pending asks as asyncio futures
    engine/runner.py                # Runner: start/answer/message/follow_up/pause/stop/recover
    bus.py                          # per-run pub/sub for SSE
    api.py                          # FastAPI app factory + routes + static
    static/                         # built web app (generated, committed in release builds only)
  tests/ ...                        # mirrors src
  web/
    package.json, vite.config.ts, tsconfig.json
    src/main.tsx, src/api.ts
    src/styles/tokens.css           # DESIGN.md tokens, light + dark, container queries
    src/shell/Shell.tsx             # sidebar/rail, lines, browser-tab alert hook
    src/lineMap/layout.ts           # stations/segments/loops from steps (pure)
    src/lineMap/LineMap.tsx         # SVG render
    src/run/reducer.ts              # applyEvent(state, event) (pure)
    src/run/useRun.ts               # snapshot + SSE subscription
    src/run/RunView.tsx, Feed.tsx, Composer.tsx, YourTurn.tsx, StepPanel.tsx
    src/home/OpenProject.tsx        # minimal project list + open folder + start run
```

---

### Task 1: Repo, CLI, guarded local server

**Files:**
- Create: `pyproject.toml`, `src/workbench/{__init__,cli,paths,security,api}.py`
- Test: `tests/test_api_guard.py`, `tests/test_paths.py`

**Interfaces:**
- Produces:
  - `paths.app_home() -> Path` (creates the folder);
  - `paths.project_key(path: Path) -> str` (12 hex chars of sha1 over `str(path.resolve()).lower()` on Windows, and the resolved path elsewhere);
  - `security.new_token() -> str` (`secrets.token_urlsafe(24)`);
  - `api.create_app(token: str, port: int, services: Services | None = None) -> FastAPI`;
  - `GET /api/health -> {"ok": true}`;
  - `cli.main(argv: list[str] | None = None) -> None`.

- [ ] **Step 1: Write failing tests**

```python
def test_api_requires_token(client_factory):
    c = client_factory(token="t1", port=4567)
    assert c.get("/api/health", headers={"host": "127.0.0.1:4567"}).status_code == 401
    assert c.get("/api/health", headers={"host": "127.0.0.1:4567", "X-Workbench-Token": "t1"}).json() == {"ok": True}

def test_api_rejects_foreign_host(client_factory):
    c = client_factory(token="t1", port=4567)
    r = c.get("/api/health", headers={"host": "evil.example:4567", "X-Workbench-Token": "t1"})
    assert r.status_code == 403

def test_app_home_respects_env(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKBENCH_HOME", str(tmp_path / "h"))
    assert paths.app_home() == tmp_path / "h" and (tmp_path / "h").is_dir()

def test_project_key_stable_for_case_on_windows(tmp_path):  # skip unless os.name == "nt"
    assert paths.project_key(tmp_path) == paths.project_key(Path(str(tmp_path).upper()))
```

- [ ] **Step 2: Run** `uv run pytest tests/test_api_guard.py tests/test_paths.py -v`. Expected: FAIL (module not found).
- [ ] **Step 3: Implement.** Guard is one middleware: `/api/*` checks the `Host` header is in `{f"127.0.0.1:{port}", f"localhost:{port}"}` (403) and then the token (401). Non-`/api` paths serve `static/` with `index.html` as fallback. `cli.main` picks a free port when none is given, prints the URL, runs uvicorn on `127.0.0.1`, and opens `http://127.0.0.1:<port>/?t=<token>&open=<abs PATH>` unless `--no-browser`.
- [ ] **Step 4: Run tests.** Expected: PASS. Then `uv run workbench --no-browser` prints a URL and `GET /api/health` with the token returns ok.
- [ ] **Step 5: Commit** `feat: guarded local server and workbench command`

---

### Task 2: Pipeline YAML schema

**Files:**
- Create: `src/workbench/pipeline.py`
- Test: `tests/test_pipeline.py`, `tests/fixtures/jira-to-mr.yaml` (the YAML the prototype's editor generates, copied exactly)

**Interfaces:**
- Produces:
  - `AgentName = Literal["claude-code","codex","github-copilot"]`;
  - `AGENT_DIRS: dict[AgentName, str] = {"claude-code": ".claude", "codex": ".codex", "github-copilot": ".github"}`;
  - pydantic `Step(id: str, name: str, type: Literal["agent","gate","check","action"], agent: AgentName | None = None, prompt: str | None = None, run: str | None = None, approver: Literal["run-owner"] = "run-owner", on_send_back: str | None = None, linked_folders: list[str] = [])`;
  - `Parallel(parallel: list[Step])`;
  - `Pipeline(name: str, default: bool = False, agent: AgentName = "claude-code", steps: list[Step | Parallel])`;
  - `PipelineError(Exception)` with `.path: Path`, `.line: int | None`, `.message: str`;
  - `load_pipeline(path: Path) -> Pipeline`;
  - `list_pipelines(project: Path) -> tuple[list[tuple[Path, Pipeline]], list[PipelineError]]`;
  - `save_pipeline(project: Path, p: Pipeline, filename: str) -> Path`;
  - `flat_steps(p: Pipeline) -> list[Step]`;
  - `station_numbers(p: Pipeline) -> dict[str, str]` (`"01"`, `"02"`, … in flat order).

- [ ] **Step 1: Write failing tests**

```python
def test_loads_prototype_yaml():
    p = load_pipeline(FIXTURES / "jira-to-mr.yaml")
    assert p.name == "Jira to MR" and p.default and p.agent == "claude-code"
    assert [s.id for s in flat_steps(p)][:3] == ["fetch-ticket", "doc-review", "write-spec"]
    assert isinstance(p.steps[5], Parallel) and [s.id for s in p.steps[5].parallel] == ["implement", "write-tests"]
    assert next(s for s in flat_steps(p) if s.id == "code-review").agent == "codex"
    assert station_numbers(p)["open-mr"] == "11"

def test_invalid_yaml_reports_line(tmp_path):
    f = tmp_path / ".claude/pipelines/bad.yaml"; f.parent.mkdir(parents=True)
    f.write_text("name: x\nsteps:\n  - id: a\n    type: agnt\n")
    with pytest.raises(PipelineError) as e: load_pipeline(f)
    assert e.value.line == 4 and "type" in e.value.message

@pytest.mark.parametrize("yaml_text,msg", [
    ("...two steps with id a...", "duplicate id"),
    ("...gate on_send_back: later-step...", "must point to an earlier step"),
    ("...check without run...", "check needs run"),
    ("...agent without prompt...", "needs prompt"),
    ("...parallel with one step...", "at least 2"),
    ("...gate inside parallel...", "gate cannot run in parallel"),
])
def test_validation_rules(tmp_path, yaml_text, msg): ...

def test_list_pipelines_reads_all_agent_dirs_and_collects_errors(tmp_path): ...
def test_save_creates_dir_and_roundtrips(tmp_path): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/test_pipeline.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Use `yaml.compose` to map a pydantic error path to a node line, so `.line` is 1-based. `save_pipeline` writes to `project / AGENT_DIRS[p.agent] / "pipelines" / filename` with keys in schema order.
- [ ] **Step 4: Run tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: pipeline YAML schema with validation`

---

### Task 3: Store and redaction

**Files:**
- Create: `src/workbench/store.py`; add `redact`, `is_secret_path` to `security.py`
- Test: `tests/test_store.py`, `tests/test_redact.py`

**Interfaces:**
- Consumes: `paths.app_home`, `paths.project_key`.
- Produces:
  - `RunStatus = Literal["queued","running","waiting","paused","failed","stopped","done"]`;
  - `Actor = Literal["you","workbench","agent"]`;
  - dataclass `Event(run_id: int, seq: int, ts: float, actor: Actor, kind: str, step_id: str | None, data: dict)`;
  - dataclass `RunRow(id, project_path, pipeline_file, title, slot_key, status, started_at, ended_at, cost_usd, tokens, budget_usd, branch)`.
  - `class Store(home: Path)` with:
    - `create_run(project: Path, pipeline_file: str, title: str, slot_key: str, branch: str | None, budget_usd: float) -> int`
    - `get_run(run_id) -> RunRow`
    - `set_status(run_id, status)`
    - `add_usage(run_id, usd: float, tokens: int)`
    - `append_event(run_id, actor, kind, step_id, data) -> Event`
    - `events(run_id, after_seq: int = 0) -> list[Event]`
    - `runs(project: Path) -> list[RunRow]`
    - `active_runs() -> list[RunRow]`
    - `append_transcript(run_id, step_id, entry: dict)`
    - `transcript(run_id, step_id) -> list[dict]`
    - `purge_transcripts(older_than_days: int) -> int`
    - `storage_bytes(project: Path) -> int`
  - `security.redact(text: str) -> str`
  - `security.is_secret_path(path: str) -> bool`
- Event kinds used by later tasks:
  - `run_started`, `step_status` `{status}`, `tool` `{verb, target, meta, diff}`, `text`, `thinking`, `ask` `{ask_id, kind, ...}`, `answer` `{ask_id, decision, note}`;
  - `message` `{text}`, `reply` `{text}`, `usage` `{usd, tokens}`, `run_status` `{status}`.

- [ ] **Step 1: Write failing tests**

```python
@pytest.mark.parametrize("raw,leaked", [
    ("password=hunter2", "hunter2"), ("Authorization: Bearer abc.def.ghi", "abc.def.ghi"),
    ("ANTHROPIC_API_KEY=sk-ant-xyz123", "sk-ant-xyz123"), ("AKIAABCDEFGHIJKLMNOP", "AKIAABCDEFGHIJKLMNOP"),
    ("jdbc:postgresql://u:secretpw@db:5432/x", "secretpw"),
    ("-----BEGIN PRIVATE KEY-----\nMIIE\n-----END PRIVATE KEY-----", "MIIE"),
])
def test_redacts_common_secrets(raw, leaked):
    assert leaked not in redact(raw) and "[redacted]" in redact(raw)

@pytest.mark.parametrize("p,secret", [(".env", True), ("conf/.env.local", True), ("a/b.pem", True),
    ("id_rsa.pub", True), ("src/env.ts", False), ("README.md", False)])
def test_is_secret_path(p, secret): assert is_secret_path(p) is secret

def test_events_are_redacted_and_ordered(store, tmp_path):
    rid = store.create_run(tmp_path, "jira-to-mr.yaml", "T", "dir:x", None, 5.0)
    store.append_event(rid, "agent", "text", "impl", {"text": "token=abc123"})
    store.append_event(rid, "you", "message", "impl", {"text": "hi"})
    ev = store.events(rid)
    assert [e.seq for e in ev] == [1, 2] and "abc123" not in json.dumps(ev[0].data)
    assert [e.seq for e in store.events(rid, after_seq=1)] == [2]

def test_transcript_gzip_roundtrip_and_redaction(store, tmp_path): ...
def test_purge_transcripts_older_than(store, tmp_path, monkeypatch): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/test_store.py tests/test_redact.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** with stdlib `sqlite3`, WAL mode, one connection guarded by a lock. Transcripts go to `transcripts/<run_id>/<step_id>.jsonl.gz`, opened in append mode (`gzip.open(..., "at")`), one JSON line per entry. `redact` runs over every string value in `data` and transcript entries before they are written.
- [ ] **Step 4: Run tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: run store with redaction`

---

### Task 4: Run slots (folder or branch worktree)

**Files:**
- Create: `src/workbench/slots.py`
- Test: `tests/test_slots.py` (uses real `git` in `tmp_path`, including a folder name with a space)

**Interfaces:**
- Consumes: `paths.app_home`, `paths.project_key`.
- Produces:
  - dataclass `Slot(key: str, cwd: Path, branch: str | None, worktree: bool)`;
  - `plan_slot(project: Path, branch: str | None) -> Slot` (no side effects);
  - `ensure_slot(slot: Slot, project: Path) -> None` (creates the worktree when needed);
  - `class SlotLocks` with `acquire(slot_key: str, run_id: int) -> int` (returns 0 if acquired, else 1-based queue position), `release(slot_key: str) -> int | None` (returns the next queued `run_id`) and `position(run_id) -> int`.

- [ ] **Step 1: Write failing tests**

```python
def test_no_git_slot_is_folder(tmp_path):
    s = plan_slot(tmp_path / "my proj", None)
    assert s.key == f"dir:{(tmp_path/'my proj').resolve()}" and s.cwd == (tmp_path/'my proj').resolve() and not s.worktree

def test_current_branch_uses_project_folder(git_repo):            # git_repo on branch main
    s = plan_slot(git_repo, None)
    assert s.branch == "main" and s.cwd == git_repo and s.key.endswith(":main")

def test_other_branch_gets_worktree(git_repo, home):
    s = plan_slot(git_repo, "feature/BRK-1482-fee-cap"); ensure_slot(s, git_repo)
    assert s.worktree and s.cwd.parent.parent == home / "worktrees"
    assert subprocess.run(["git", "-C", s.cwd, "branch", "--show-current"], capture_output=True, text=True).stdout.strip() == "feature/BRK-1482-fee-cap"

def test_same_slot_queues():
    l = SlotLocks(); assert l.acquire("k", 1) == 0; assert l.acquire("k", 2) == 1; assert l.release("k") == 2

def test_ensure_slot_is_idempotent(git_repo, home): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/test_slots.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Detect git with `git -C <p> rev-parse --show-toplevel`. Repo key is `project_key(toplevel)`. The worktree path is `app_home()/"worktrees"/<repo key>/<branch with / replaced by __>`. The command is `git worktree add <path> <branch>`, falling back to `-b <branch>` from `HEAD` when the branch doesn't exist. All `subprocess.run` calls use list args, `check=True` and `text=True`.
- [ ] **Step 4: Run tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: run slots per folder or branch worktree`

---

### Task 5: Provider interface, fake provider, "always allow" writer

**Files:**
- Create: `src/workbench/providers/{__init__,base,fake}.py`, `src/workbench/settings_local.py`
- Test: `tests/test_fake_provider.py`, `tests/test_settings_local.py`

**Interfaces:**
- Produces, in `providers/base.py`:
  - `Decision = Literal["allow_once","always","deny"]`;
  - dataclass `PermissionAsk(step_id: str, tool: str, input: dict, rule: str)`;
  - dataclass `AgentEvent(kind: Literal["text","thinking","tool","tool_result","session"], data: dict)`. Tool `data` is `{verb, target, meta, diff: [add, del] | None}`; session `data` is `{session_id}`;
  - dataclass `StepRequest(run_id: int, step_id: str, prompt: str, cwd: Path, add_dirs: list[Path], resume_session: str | None, budget_usd: float | None)`;
  - dataclass `StepResult(ok: bool, session_id: str | None, cost_usd: float, tokens: int, summary: str, error: str | None = None)`.
  - `Provider` protocol with:
    - `name: AgentName`
    - `available() -> tuple[bool, str]`
    - `async run_step(req, on_event: Callable[[AgentEvent], Awaitable[None]], ask: Callable[[PermissionAsk], Awaitable[Decision]]) -> StepResult`
    - `async steer(run_id: int, step_id: str, text: str) -> None`
    - `async follow_up(session_id: str, cwd: Path, text: str, on_event) -> StepResult`
    - `async cancel(run_id: int, step_id: str) -> None`
- Produces, in `providers/fake.py`: `FakeProvider(script: dict[str, list[AgentEvent | PermissionAsk | StepResult]])`. It emits in order, awaits `ask` for each `PermissionAsk`, and records `steered: list[tuple[str, str]]`.
- Produces, in `settings_local.py`:
  - `rule_for(tool: str, input: dict) -> str`: `Bash` with command `"mvn -q test"` gives `"Bash(mvn *)"`; other tools give the tool name;
  - `add_allow(project: Path, rule: str) -> Path`: merges into `permissions.allow` in `<project>/.claude/settings.local.json`, creating the file and folder and keeping other keys.

- [ ] **Step 1: Write failing tests**

```python
async def test_fake_provider_emits_and_asks():
    asks = []
    p = FakeProvider({"impl": [AgentEvent("tool", {"verb": "Read", "target": "a.java", "meta": None, "diff": None}),
                               PermissionAsk("impl", "Bash", {"command": "mvn -q test"}, "Bash(mvn *)"),
                               StepResult(True, "s1", 0.12, 900, "done")]})
    got = []
    async def ask(a): asks.append(a); return "allow_once"
    r = await p.run_step(StepRequest(1, "impl", "x", Path("."), [], None, None), lambda e: _append(got, e), ask)
    assert r.ok and r.session_id == "s1" and asks[0].rule == "Bash(mvn *)" and got[0].data["verb"] == "Read"

def test_rule_for_bash_uses_first_word(): assert rule_for("Bash", {"command": "mvn -q -pl pricing test"}) == "Bash(mvn *)"
def test_add_allow_merges_existing(tmp_path):
    f = tmp_path / ".claude/settings.local.json"; f.parent.mkdir(); f.write_text('{"model":"x","permissions":{"allow":["Read"]}}')
    add_allow(tmp_path, "Bash(mvn *)"); add_allow(tmp_path, "Bash(mvn *)")
    assert json.loads(f.read_text()) == {"model": "x", "permissions": {"allow": ["Read", "Bash(mvn *)"]}}
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: provider protocol, fake provider, always-allow rules`

---

### Task 6: Claude Code provider (Agent SDK adapter)

**Files:**
- Create: `src/workbench/providers/claude.py`
- Test: `tests/test_claude_adapter.py` (pure mapping and callback tests with stub objects), `tests/test_claude_live.py` (marked `live`, skipped unless `WORKBENCH_LIVE=1`)

**Interfaces:**
- Consumes: `providers.base` (all), `security.is_secret_path`, `settings_local.rule_for`.
- Produces:
  - `ClaudeCodeProvider()` implementing `Provider` with `name = "claude-code"`;
  - pure `to_events(msg) -> list[AgentEvent]`;
  - `make_can_use_tool(step_id: str, ask) -> CanUseTool`.
- SDK facts this task relies on (verified against the docs on 2026-11-26):
  - import with `from claude_agent_sdk import ClaudeSDKClient, ClaudeAgentOptions, AssistantMessage, ResultMessage, SystemMessage, TextBlock` and `from claude_agent_sdk.types import PermissionResultAllow, PermissionResultDeny, ToolPermissionContext`;
  - the options are `ClaudeAgentOptions(cwd=..., setting_sources=["user","project","local"], can_use_tool=..., add_dirs=[...], resume=..., max_budget_usd=..., permission_mode="default")`;
  - steering is `await client.interrupt()`, drain `receive_response()`, then `await client.query(text)`;
  - `ResultMessage` has `.total_cost_usd`, `.usage`, `.session_id`, `.is_error`, `.subtype`.

- [ ] **Step 1: Spike.** Install the package (`uv add claude-agent-sdk`). Confirm the field names of `ThinkingBlock`, `ToolUseBlock` and `ToolResultBlock`, and how the init `SystemMessage` carries `session_id`, with `python -c "import claude_agent_sdk, inspect; print(inspect.signature(claude_agent_sdk.ToolUseBlock))"` (repeat for each). Write the findings as a module docstring in `claude.py`.
- [ ] **Step 2: Write failing tests**

```python
def test_tool_use_maps_to_tool_event():
    msg = stub_assistant([stub_tool_use("Edit", {"file_path": "pricing/QuoteService.java", "old_string": "a\nb", "new_string": "a\nb\nc"})])
    [e] = to_events(msg)
    assert e.kind == "tool" and e.data["verb"] == "Edited" and e.data["target"] == "pricing/QuoteService.java" and e.data["diff"] == [1, 0]

def test_text_and_thinking_map(): ...
def test_result_message_maps_to_step_result(): ...

async def test_secret_path_denied_without_ask():
    called = False
    async def ask(a): nonlocal called; called = True; return "allow_once"
    cb = make_can_use_tool("impl", ask)
    r = await cb("Read", {"file_path": "config/.env"}, stub_ctx())
    assert r.behavior == "deny" and not called

async def test_bash_asks_and_maps_always_to_allow():
    cb = make_can_use_tool("tests", lambda a: _ret("always"))
    assert (await cb("Bash", {"command": "mvn -q test"}, stub_ctx())).behavior == "allow"
```

- [ ] **Step 3: Run** `uv run pytest tests/test_claude_adapter.py -v`. Expected: FAIL.
- [ ] **Step 4: Implement.** Use one `ClaudeSDKClient` per running step, kept in `self._clients[(run_id, step_id)]`.
  - `run_step` connects, sends `query(req.prompt)`, and streams `receive_response()` through `to_events`. It emits a `session` event as soon as the session id is known, so restart recovery can resume. It returns at `ResultMessage`.
  - `steer` interrupts and drains the stream, then sends `query(f"A message from the person running this pipeline: {text}\nTake it into account and continue the step.")`. The step keeps streaming because `run_step` keeps reading.
  - `follow_up` opens a new client with `resume=session_id` and runs one turn.
  - The `can_use_tool` callback uses `is_secret_path` on any `file_path`/`path`/`pattern` input to deny with the message `"Secrets are off limits in Workbench."`. Otherwise it awaits `ask`. The `ask` caller handles writing the `always` rule (Task 8).
  - Tool verbs map: `Read`→"Read", `Edit`/`MultiEdit`→"Edited", `Write`→"Created", `Grep`/`Glob`→"Searched for", `Bash`→"Ran". Others keep the tool name.
- [ ] **Step 5: Run tests.** Expected: PASS. Optionally run `WORKBENCH_LIVE=1 uv run pytest tests/test_claude_live.py`, which runs a one-line prompt in a temp folder and asserts a `ResultMessage` with `total_cost_usd > 0`.
- [ ] **Step 6: Commit** `feat: Claude Code provider over the Agent SDK`

---

### Task 7: Engine: compile a pipeline into a LangGraph graph

**Files:**
- Create: `src/workbench/engine/{__init__,state,graph}.py`
- Test: `tests/test_graph.py`

**Interfaces:**
- Consumes: `pipeline.Pipeline/Step/Parallel/flat_steps`, `providers.base.StepRequest/StepResult`.
- Produces:
  - `RunState = TypedDict(run_id: int, status: dict[str, str], sessions: dict[str, str], rework: int, note: str | None)`. Each status is one of `wait|run|ask|done|failed|skipped`. The state holds ids and statuses only.
  - `StepRunner` protocol with `async agent(step: Step, state: RunState) -> dict` (returns a state update) and `async check(step: Step, state: RunState) -> bool`.
  - `compile_pipeline(p: Pipeline, steps: StepRunner, checkpointer) -> CompiledStateGraph`.
- Node semantics:
  - **agent/action:** `await steps.agent(...)`, which sets `status[id] = "done"`.
  - **check:** run `steps.check`. On failure it sets `"failed"` and calls `interrupt({"kind": "check_failed", "step": id})`. A resume value of `"retry"` re-runs the check node; `"stop"` ends the run.
  - **gate:** `interrupt({"kind": "gate", "step": id})`. A resume value of `{"decision": "approve"}` gives `done`. `{"decision": "send_back", "note": str}` returns `Command(goto=<on_send_back node>, update={"rework": +1, "note": note, "status": {back and every step after it: "wait"}})`.
  - **parallel:** fan out with edges from the previous node to each branch, and join with `graph.add_edge([a, b], next)`.

- [ ] **Step 1: Write failing tests** (with an in-memory `StepRunner` that records calls and `InMemorySaver`)

```python
async def test_linear_run_completes_in_order(): ...           # agent → check(ok) → action: calls in order, all done
async def test_gate_interrupts_then_approve_continues():
    g = compile_pipeline(load("jira-to-mr.yaml"), rec, InMemorySaver())
    out = await g.ainvoke(initial(1), cfg(1))
    assert out["__interrupt__"][0].value == {"kind": "gate", "step": "doc-review"}
    out = await g.ainvoke(Command(resume={"decision": "approve"}), cfg(1))
    assert out["__interrupt__"][0].value["step"] == "spec-review"
async def test_send_back_reruns_target_and_following_steps(): ...   # sign-off send_back → implement runs twice, rework == 1, note passed
async def test_parallel_steps_both_run_before_join(): ...           # implement and write-tests both recorded before run-tests
async def test_failed_check_waits_then_retry(): ...                 # check False → interrupt check_failed; resume "retry" with check True → continues
async def test_state_has_no_transcript_text(): ...                  # every value in final state is str/int/dict of str — no lists of events
```

- [ ] **Step 2: Run** `uv run pytest tests/test_graph.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Node names are step ids. The `status` channel merges with a dict-merge reducer, because parallel branches write concurrently.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: compile pipelines to LangGraph with gates, checks, parallel, send-back`

---

### Task 8: Runner: asks, messages, budget, pause/stop, recovery

**Files:**
- Create: `src/workbench/engine/{asks,runner}.py`, `src/workbench/bus.py`
- Test: `tests/test_runner.py` (FakeProvider + temp home, `AsyncSqliteSaver` on a temp file)

**Interfaces:**
- Consumes: Tasks 2–7 (`Store`, `plan_slot/ensure_slot/SlotLocks`, `Provider`, `compile_pipeline`, `add_allow`, `rule_for`).
- Produces:
  - `AskRegistry` with `open(run_id, kind: Literal["permission","gate","check_failed","budget"], step_id, payload) -> tuple[str, Future]`, `resolve(ask_id, value) -> None` and `pending(run_id) -> list[dict]`;
  - `EventBus` with `publish(e: Event)` and `subscribe(run_id) -> AsyncIterator[Event]`.
  - `Runner(store, providers: dict[AgentName, Provider], locks: SlotLocks, bus: EventBus, checkpoint_path: Path)` with:
    - `async start(project: Path, pipeline_file: str, title: str, branch: str | None, budget_usd: float = 5.0) -> int`
    - `async answer(run_id: int, ask_id: str, decision: str, note: str | None = None) -> None`
    - `async message(run_id: int, step_id: str, text: str) -> None`
    - `async follow_up(run_id: int, step_id: str, text: str) -> None`
    - `async pause(run_id)`, `async resume(run_id)`, `async stop(run_id)`
    - `async recover() -> None`
    - `snapshot(run_id) -> dict` with keys `run`, `steps` `[{id, no, name, type, agent, status, secs, cost}]`, `pending` and `queue_position`.
- Rules:
  - The agent for a step is `step.agent or pipeline.agent`.
  - Each event is stored first, then published.
  - For a permission ask, `always` calls `add_allow(slot project, ask.rule)` before allowing.
  - Gate and check asks resume the graph with `Command(resume=...)`.
  - Before every agent step, if `run.cost_usd >= run.budget_usd`, open a `budget` ask whose answers are `raise` (+5.00) or `stop`.
  - A `message` to a step that is not running is refused with `ValueError("step is not running")`.
  - `follow_up` uses the stored session id and records `message` and `reply` events.
  - `recover` handles each `running`/`waiting` run from `store.active_runs()`. It re-acquires slots, then rebuilds the graph with the same `thread_id`. If the checkpoint has interrupts, it re-opens the same asks without running anything. Otherwise it re-invokes the graph, and the interrupted agent step reruns with `resume_session`.

- [ ] **Step 1: Write failing tests**

```python
async def test_happy_path_events_and_status(runner, project): ...      # start → asks answered → run_status done; events include run_started, step_status, tool, answer
async def test_always_allow_writes_settings_local(runner, project): ...
async def test_message_steers_running_step(runner, fake): ...          # fake.steered == [("implement", "also cover a zero fee")]
async def test_message_to_finished_step_rejected(runner): ...
async def test_follow_up_on_finished_step_records_reply(runner): ...
async def test_budget_pause_before_agent_step(runner): ...             # budget 0.10, first step costs 0.12 → budget ask before step 2
async def test_queued_run_starts_after_first_finishes(runner, project): ...  # second start on same slot → status queued, position 1 → runs after first is done
async def test_recover_republishes_pending_gate(tmp_home, project): ...      # runner A reaches gate; new Runner B on same home .recover() → pending has same gate, no new agent calls
async def test_restart_during_permission_reruns_step_with_resume(tmp_home, project): ...  # session event stored → after recover the step's StepRequest.resume_session == "s1"
async def test_stop_cancels_provider_and_releases_slot(runner): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/test_runner.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** One `asyncio.Task` per run drives `graph.ainvoke` until interrupt or end. The `StepRunner` given to the graph calls the provider, mirrors `AgentEvent`s to `store.append_event`, `store.append_transcript` and the bus, and adds usage. Interrupts become asks and the task waits on their futures.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: runner with asks, steering, budget, queue and restart recovery`

---

### Task 9: HTTP API and SSE

**Files:**
- Modify: `src/workbench/api.py`
- Test: `tests/test_api.py` (TestClient + FakeProvider services)

**Interfaces:**
- Consumes: `Runner`, `Store`, `list_pipelines`, `station_numbers`.
- Produces routes. All `/api` routes are guarded as in Task 1, and errors are JSON `{"error": str}`.
  - `GET /api/projects`: recent projects `[{key, path, name, line_index}]`, where `line_index` is the order of first open, mod 4, and picks the line colour.
  - `POST /api/projects {path}`: 404 if the folder is missing.
  - `GET /api/projects/{key}/pipelines`: returns `{pipelines: [{file, name, default, agent, steps: [{id, no, name, type, agent, parallel_group}]}], errors: [{file, line, message}]}`.
  - `POST /api/projects/{key}/runs {pipeline_file, title, branch?, budget_usd?}` returns `{run_id, queue_position}`.
  - `GET /api/runs/{id}` returns `Runner.snapshot`.
  - `GET /api/runs/{id}/events`: SSE stream of `{seq, ts, actor, kind, step_id, data}`. It honours `Last-Event-ID` by replaying `store.events(after_seq)` before switching to live events.
  - `POST /api/runs/{id}/answer {ask_id, decision, note?}`.
  - `POST /api/runs/{id}/steps/{step}/messages {text}`: 409 if the step is not running.
  - `POST /api/runs/{id}/steps/{step}/follow-up {text}`.
  - `POST /api/runs/{id}/{pause|resume|stop}`.
  - `GET /api/runs/{id}/steps/{step}/transcript`.

- [ ] **Step 1: Write failing tests**

```python
def test_list_pipelines_skips_broken_file(api, project_with_bad_yaml):
    r = api.get(f"/api/projects/{key}/pipelines").json()
    assert [p["name"] for p in r["pipelines"]] == ["Jira to MR"] and r["errors"][0]["line"] == 4

def test_start_run_and_stream_replays_from_last_event_id(api, project): ...
def test_answer_unknown_ask_is_404(api): ...
def test_message_to_idle_step_is_409(api): ...
def test_open_missing_folder_is_404(api): ...
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** with `sse_starlette.EventSourceResponse`. The SSE `id` is `seq`. Also add a demo mode:
  - `cli.main` wires `FakeProvider(DEMO_SCRIPT)` for every agent name when env `WORKBENCH_FAKE=1`. `DEMO_SCRIPT` lives in `src/workbench/providers/demo.py`; it replays the prototype's transcript lines, the `mvn` permission ask and per-step costs.
  - Create `tests/fixtures/demo-project/.claude/pipelines/jira-to-mr.yaml`, a copy of the Task 2 fixture.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: HTTP API with SSE event stream`

---

### Task 10: Web foundation: tokens, shell, line map

**Files:**
- Create: `web/` (Vite React TS), `web/src/styles/tokens.css`, `web/src/shell/Shell.tsx`, `web/src/shell/useTabAlert.ts`, `web/src/lineMap/{layout.ts,LineMap.tsx}`, `web/src/api.ts`
- Test: `web/src/lineMap/layout.test.ts`, `web/src/shell/useTabAlert.test.ts`

**Interfaces:**
- Consumes: `GET /api/projects`. The token is read once from the `t` query param into `sessionStorage`, and `api.ts` sends `X-Workbench-Token` on every call.
- Produces:
  - `type StationState = "done" | "run" | "ask" | "wait" | "failed"`;
  - `type StationIn = { id: string; no: string; name: string; type: "agent"|"gate"|"check"|"action"; parallelGroup: number | null; backTo: string | null; state: StationState; sub: string }`;
  - `layout(stations: StationIn[], width = 1000): { pos: Record<string, {x: number; y: number; labelAbove: boolean}>; segments: {from: string; to: string; d: string}[]; loops: {from: string; to: string; d: string}[] }`;
  - `<LineMap stations lineColor selected onSelect />`;
  - `useTabAlert(pending: boolean, title: string)`, which sets `document.title` to `"(1) Your turn · Workbench"` while pending and swaps the favicon to the alert variant;
  - `<Shell lines current onNavigate>{children}</Shell>`.

- [ ] **Step 1: Write failing tests**

```ts
test("main line on y=96, parallel pair on 56/136, labels alternate when more than nine stages", () => {
  const out = layout(PROTOTYPE_STATIONS)            // the 11 stations of jira-to-mr with implement+write-tests parallel
  expect(out.pos["implement"]).toMatchObject({ y: 56, labelAbove: true })
  expect(out.pos["write-tests"].y).toBe(136)
  expect(out.pos["fetch-ticket"]).toMatchObject({ x: 50, y: 96 })
  expect(out.segments.filter(s => s.to === "run-tests")).toHaveLength(2)
  expect(out.loops).toEqual([expect.objectContaining({ from: "sign-off", to: "implement" })])
})
test("tab title shows your turn while pending and restores after", () => { ... })
```

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Port the prototype's `stages()`/`layoutEM()` into `layout.ts`. `LineMap.tsx` renders the hollow track ahead (outline and inner stroke), the solid done track with a 900 ms dash draw, station bullets, gates as interchange capsules, ping rings only on `run`/`ask`, and the dotted send-back loop.
  - `tokens.css` takes its values from the `DESIGN.md` frontmatter (light at `:root`, dark under `prefers-color-scheme` and `[data-theme=dark]`) and imports the two `@fontsource` faces.
  - `Shell` has a container query at 1180px that switches to the 64px rail.
- [ ] **Step 4: Run.** Expected: PASS. Then run `npm --prefix web run dev` against a running server and check by eye that the shell and an empty map render in light and dark.
- [ ] **Step 5: Commit** `feat(web): tokens, shell and line map`

---

### Task 11: Web run view

**Files:**
- Create: `web/src/run/{reducer.ts,useRun.ts,RunView.tsx,Feed.tsx,Composer.tsx,YourTurn.tsx,StepPanel.tsx}`, `web/src/home/OpenProject.tsx`
- Test: `web/src/run/reducer.test.ts`, `web/src/run/YourTurn.test.tsx`, `web/src/run/Composer.test.tsx`

**Interfaces:**
- Consumes:
  - Task 9 routes;
  - `layout`, `LineMap`, `Shell`, `useTabAlert`;
  - snapshot shape `{run, steps, pending, queue_position}`;
  - event shape `{seq, actor, kind, step_id, data}`.
- Produces:
  - `type RunUI = { run; steps; pending: Ask[]; feed: FeedItem[]; lastSeq: number }`;
  - `applyEvent(s: RunUI, e: ServerEvent): RunUI` (pure, ignores `seq <= lastSeq`);
  - `useRun(runId): { state, answer(askId, decision, note?), send(stepId, text), followUp(stepId, text), pause(), resume(), stop() }`.
- Screen layout, copied from the prototype:
  - **Header:** crumbs, title with key, status chip in words, branch, elapsed time, Pause/Stop.
  - **Map card:** cost with a meter against the budget, tokens, sent-back count.
  - **"What the agents are doing":** step filters; tool rows with icon, verb, mono target and green/red diff counts; italic thinking rows; chat bubbles.
  - **Composer:** "To" chips for each running agent step. Enter sends.
  - **"Your turn":** exactly one card or the empty state. Permission card: "Allow once", "Always allow <cmd> ", "Don't allow", plus the settings note. Gate card: facts and an optional note, then "Approve and open MR" and "Send back". Check-failed card: "Retry" and "Stop the run". Budget card: "Allow $5.00 more" and "Stop the run".
  - **Step panel:** clicking a station opens it in place of the transcript panel, non-modal. It has a transcript (live or finished), files changed and instructions. For a finished step the composer calls `followUp`.
  - **OpenProject:** recent projects list, a path input "Open a folder…", a pipeline select (default first), title and branch inputs, and "Start run". It shows the queue position when one is returned.

- [ ] **Step 1: Write failing tests**

```ts
test("reducer dedupes replayed events and tracks pending asks", () => {
  let s = applyEvent(initial, ev(5, "ask", "write-tests", { ask_id: "a1", kind: "permission", tool: "Bash", input: { command: "mvn -q test" } }))
  s = applyEvent(s, ev(5, "ask", "write-tests", { ask_id: "a1", kind: "permission" }))      // replay
  expect(s.pending).toHaveLength(1)
  s = applyEvent(s, ev(6, "answer", "write-tests", { ask_id: "a1", decision: "allow_once" }))
  expect(s.pending).toHaveLength(0)
})
test("permission card shows the exact command unbroken and three actions", () => { ... })   // getByText("mvn -q test"); buttons Allow once / Always allow mvn / Don't allow
test("composer is disabled with a reason while only a gate waits", () => { ... })          // placeholder "The run is waiting for your answer on the right."
test("nothing-waiting empty state copy", () => { ... })                                    // "Nothing needs you right now"
```

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement.** `useRun` loads the snapshot, opens an `EventSource`, applies events, and reconnects with the last `seq`. `useTabAlert(state.pending.length > 0, …)` drives the tab. Red appears only on asks.
- [ ] **Step 4: Run tests.** Expected: PASS. Then do the end-to-end check by eye:
  1. Start the server with the fake provider (`WORKBENCH_FAKE=1 uv run workbench`, which wires `FakeProvider` with the prototype script).
  2. Open `fixtures/demo-project`, start "Jira to MR" and answer the permission card, then the gate.
  3. Send a message to Implement.
  4. Restart the server while the gate waits, and confirm the gate card returns.
- [ ] **Step 5: Commit** `feat(web): run view with asks, chat and step panel`

---

### Task 12: Package and install

**Files:**
- Modify: `pyproject.toml` (include `src/workbench/static/**`), `web/vite.config.ts` (`build.outDir = "../src/workbench/static"`), `README.md`
- Test: `tests/test_static.py`

**Interfaces:**
- Consumes: everything.
- Produces: a wheel whose `workbench` command serves the built UI.

- [ ] **Step 1: Write failing test.** `test_index_served_without_token`: `GET /` returns `index.html` containing `<div id="root">`. Static files need no token; `/api` still does.
- [ ] **Step 2: Run.** Expected: FAIL until the build output exists.
- [ ] **Step 3: Build and wire.** Run `npm --prefix web ci && npm --prefix web run build`, then confirm `src/workbench/static/index.html` exists and the fonts load from `/assets/` (no request to fonts.googleapis.com).
- [ ] **Step 4: Install smoke test.** Run `uv tool install --force .`. Then, from another folder, run `workbench C:\path\to\a\project`. Expected: the browser opens, the project is listed, and a run with the real Claude Code provider reaches its first permission ask.
- [ ] **Step 5: README.** Cover install (`uv tool install`), update (`uv tool upgrade workbench`), the app home location, pipeline locations per agent, and the run slot rules (one run per folder or per branch).
- [ ] **Step 6: Commit** `build: package web UI into the workbench wheel`

---

## Later plans (not in this plan)

- **Plan 2 – Pipeline editor:** the map editor, inspector and live YAML from the prototype (D11), using `save_pipeline`.
- **Plan 3 – Home, history and audit:** the All lines home (D14), and runs with an audit timeline, "Resume from …" and storage/retention (D15, §6).
- **Plan 4 – Agents and settings:** the project agent picker, Codex and GitHub Copilot providers behind `Provider` (D12), and linked folders with the access request (D13).
- **Plan 5 – Polish:** notifications (sound), phone width, transcript retention job, single-file `.exe` if wanted.
