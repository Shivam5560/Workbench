# Workbench Home, History and Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Review:** one whole-branch review at the end, on the most capable model. There are no per-task reviews (user rule). Each task still ends green and committed.
>
> **Tiers:** every task heading carries an implementer tier. `haiku` tasks give the complete code: copy it, run the tests. `sonnet` tasks need judgment inside the interfaces given. `opus` is for the recovery and concurrency work.

**Goal:** This plan combines Plan 3 and Plan 5.
- **Plan 3:** a developer sees every open project on one "All lines" home, with what needs them first (D14). They open a project's history: each run has a mini map, its cost and its outcome, and an audit timeline. From there they resume a failed run from its station or run a finished one again (D15).
- **Plan 5:** the app alerts them when a run needs them while they are away, and works at phone width. It also closes the leftovers from Plans 1 and 2.

**Architecture:**
- The server adds read models over what Plan 1 already stores:
  - a run summary (a mini-map string, the open ask, the resume station);
  - audit lines, the plain-language timeline written from the `events` table;
  - a home model across projects;
  - one global SSE stream that carries every run's status-changing events.
- The browser keeps one global EventSource. Each event refetches `/api/home`, and from that one model it drives:
  - the sidebar counts and the tab title;
  - the toast, the system notification and the sound;
  - the reconnecting indicator.
- Resume from a station reuses the run's LangGraph checkpoint. A failed agent node re-runs, and a failed check is retried through its pending interrupt. Finished runs keep only their latest checkpoint (§6).

**Tech Stack:** no new dependencies.
- Backend: the existing FastAPI, LangGraph, `aiosqlite` and sse-starlette.
- Frontend: React 18 and Vitest.
- Browser APIs only: `EventSource`, `Notification`, `AudioContext`.

**Spec:**
- `docs/spec/2026-11-26-pipeline-workbench-design.md`: D10 (replay), D14, D15, §5 Security, §6 (retention).
- `docs/spec/DESIGN.md`: the tokens and the nine named rules. The ones used most here are The Your Turn Rule, Only Floaters Cast Shadows, The Map Never Squeezes, The Themed Scrollers and The Tabular Rule.
- `docs/spec/PRODUCT.md`.
- `docs/spec/design/line-map.html`, the approved prototype. These parts of it:
  - the `data-v="home"` and `data-v="hist"` markup;
  - `renderHome`, `linesData`, `renderHist`, `RUNS`, `audit27` and `mini()`;
  - `toast()` with the `.toast` CSS;
  - `showTip()` with the `.tip` CSS (the station hover card);
  - `.rw.on` (the active orange send-back loop);
  - `replay()` in the step drawer;
  - the `.lrow`, `.mini`, `.hbody`, `.oc`, `.tl` and `.store` CSS.
- For what exists already: Plan 1 `docs/superpowers/plans/2026-11-26-workbench-walking-skeleton.md` and Plan 2 `docs/superpowers/plans/2026-11-27-workbench-pipeline-editor.md`.

## Global Constraints

- Every Global Constraint of Plans 1 and 2 still holds.
  - The new SSE route `/api/events` takes the token as `?t=`, as `/api/runs/<id>/events` does. No other route does.
  - Nothing new is written into a project.
- The Your Turn Rule: signal red only for "your turn". That covers the asking station, the Your turn pill and count, the toast and its Review button, the home row that needs you (red border at 45%), and the `ask` outcome chip.
  - These are never red: a failed run or the `fail` outcome chip (ink on sunk with a rule-2 ring), "Reconnecting…", "Claude Code not found", Stop, and errors.
- Copy comes from the prototype. Where the prototype has sample-specific text (MR numbers, "Tests pass and the review is done"), this plan sets the generic text, and that text is final. Prototype strings used:
  - "All lines", "needs you", "running", "lines open", "Create a pipeline", "Recent across all lines";
  - "History and audit", "All", "Not finished", "Finished";
  - the table heads "Run", "Progress", "Started", "Cost", "Outcome";
  - "Open run", "Resume from <no> <name>", "Run again";
  - "Storage for this project: <size>", "Transcripts kept <n> days";
  - "Review" (the toast button);
  - "Done", "Working", "Waiting for you", "Not started", "Agent", "Time", "Cost", "Tokens", "Click to open this step";
  - "Send back loop", "Replay", "Claude Code connected".
- Numbers:
  - transcript retention defaults to 30 days, and the UI offers 7, 14, 30 or 90 days;
  - the retention pass runs at startup and then every 6 hours;
  - the toast hides after 4200 ms;
  - replay reveals one row every 380 ms;
  - the mini map is 92px wide in history and `min(330, stations × 30)`px on home, with a 5px track and 4.2px stations;
  - the station card is 244px wide;
  - home "recent" shows 8 lines, and the history list shows the newest 100 runs.
- DESIGN.md rules:
  - only the toast and the station card cast `--shadow-float`;
  - tabular figures for cost, time and counts;
  - mono only for paths and commands;
  - one easing, `var(--ease)`;
  - `prefers-reduced-motion` turns off the pings, the flowing loop and the toast slide (the existing global rule already does this);
  - inner scrollers hide their scrollbar arrow buttons.
- Phone width: at a container width of 480px or less (checked at 390 × 844), nothing scrolls the page sideways. The line map scrolls inside its card (The Map Never Squeezes Rule).
- Out of scope:
  - the single `.exe`;
  - Codex and Copilot providers, the project agent picker and linked folders (Plan 4). The project "settings" nav item keeps going to the project page.

## Review Focus

1. **The server restarts between a run failing and the person pressing "Resume from <station>", and the finished-run checkpoint prune has already run.** The run resumes at that station from its kept checkpoint. Earlier stations are not re-run. *(Task 2: `test_resume_after_restart`. Task 3: `test_failed_run_resumes_after_prune`)*
2. **A Your turn ask opens while the tab is hidden, or while the person is on another screen.**
   - They get one toast (only when away from a run view) and, if the tab is hidden, one notification with sound. A later refresh never repeats it.
   - Muted means no sound and no notification.
   - Asks that were already open when the page loaded never sound.

   *(Task 7: `alerts once per new ask and respects mute`)*
3. **The workbench process goes away (terminal closed, laptop asleep) and comes back.** The sidebar says "Reconnecting…", then "Can't reach Workbench. Is it still running in your terminal?" after 30 s. When the stream reopens, home and counts refresh, and nothing is counted twice. *(Task 6: `shows reconnecting and refreshes on reconnect`)*
4. **Two runs of one project on different branches, one of them waiting.** Home shows the waiting run on that project's row, and the line counts once in "needs you". History lists both runs. *(Task 4: `test_home_prefers_waiting_run_and_counts_line_once`)*
5. **An agent reaches for a secret through glob or quoting tricks** (`Grep glob ".env*"`, `cat .e*`, `cat .en''v`, `Glob "**/*.p?m"`). It is denied. Ordinary globs (`*`, `**/*.ts`, `ls *`) still run. *(Task 1: `test_glob_forms_are_secret`, `test_plain_globs_are_not_secret`, `test_secret_globs_and_quotes_denied`)*

---

## File Structure

```
src/workbench/
  security.py        # is_secret_path: + glob forms and one level of {a,b}
  providers/claude.py# _touches_secret: Bash words with quotes removed
  slots.py           # collision-free worktree names, reuse existing worktree, git stderr in errors
  engine/steps.py    # check: kill the whole process tree on cancel; stale budget ask expired
  engine/asks.py     # + discard(), is_open()
  engine/runner.py   # resume_from, run_again, resume_station, summary, _expire, checkpoint prune; start checks available()
  pipeline.py        # + AGENT_LABELS (moved from api.py)
  store.py           # settings table, storage_bytes incl. events, recent_runs, projects()+first_opened, retention_pass/loop
  audit.py           # NEW: audit_lines(events, steps) -> plain-language timeline
  bus.py             # + subscribe_all()
  api.py             # runs list, audit, home, settings, resume-from, again, global SSE; retention task; atomic save keeps mode
tests/
  test_redact.py, test_claude_adapter.py, test_slots.py, test_runner.py, test_store.py, test_pipeline_save_api.py  # extended
  test_audit.py      # NEW (Task 4); resume tests go in test_runner.py and API tests in test_api.py (their fixtures live there)
web/src/
  api.ts                    # + history/home/settings/resume/again calls and types
  history/mini.tsx          # NEW: <Mini states line width/>
  history/when.ts           # NEW: when(), ago(), dayWord(), fmtBytes()
  history/HistoryView.tsx   # NEW: runs table + audit (D15)
  history/history.css       # NEW: .hbody .runs table .oc .ahead .tl .store
  home/useHome.ts           # NEW: /api/home + global EventSource + connection state
  home/status.ts            # NEW: homeStatus(line, now) -> {cls, words, sub}
  home/HomeView.tsx         # NEW: All lines rows + recent (D14)  (replaces OpenProject's list)
  home/ProjectPage.tsx      # NEW: OpenProject's start card + pipelines card, moved verbatim
  home/OpenProject.tsx      # deleted (split into HomeView + ProjectPage)
  shell/Shell.tsx           # + foot prop; counts from home
  shell/alerts.ts           # NEW: askAlert copy, beep(), notify(), alertsOn/setAlertsOn
  shell/useAlerts.ts        # NEW: toast + notification + sound on new asks
  shell/Toast.tsx           # NEW
  shell/useTabAlert.ts      # count instead of boolean; owned by App
  run/reducer.ts            # + reworking (active send-back loops)
  run/StationCard.tsx       # NEW: hover/focus card
  run/StepPanel.tsx         # + Replay
  run/RunView.tsx           # station card, loopOn, no own useTabAlert
  lineMap/layout.ts         # loops: per-target height and label
  lineMap/LineMap.tsx       # onHover, loop on/label
  editor/EditorView.tsx     # discard bar closes when not dirty
  App.tsx                   # screens: home | run | hist | project page | editor
```

---

### Task 1: Backend hardening [tier: haiku]

**Files:**
- Modify:
  - `src/workbench/security.py`, `src/workbench/providers/claude.py` (secret globs);
  - `src/workbench/slots.py` (worktree names, git errors);
  - `src/workbench/engine/steps.py` (process-tree kill);
  - `src/workbench/api.py` (`_write_atomic`; `AGENT_LABELS` import);
  - `src/workbench/pipeline.py` (`AGENT_LABELS`);
  - `src/workbench/engine/runner.py` (`start` checks `available()`).
- Test: `tests/test_redact.py`, `tests/test_claude_adapter.py`, `tests/test_slots.py`, `tests/test_runner.py`, `tests/test_pipeline_save_api.py`

**Interfaces:**
- Consumes: Plan 1's `is_secret_path`, `_touches_secret`, `plan_slot`, `ensure_slot`, `Steps.check`, `_write_atomic` and `Runner.start`.
- Produces:
  - `pipeline.AGENT_LABELS: dict[AgentName, str]`. `api.py` imports it from here.
  - `Runner.start` raises `ValueError("Claude Code not found: <reason>")` when a needed provider's `available()` is false.
  - `slots._git` raises `RuntimeError("git <args> failed: <stderr>")`.
  - Worktree folders are named `<readable>-<8 hex>`.

- [ ] **Step 1: Write the failing tests**

`tests/test_redact.py`, appended:
```python
@pytest.mark.parametrize("p", [".env*", "**/.env*", ".e*", "*.p?m", "[.]env", "src/.{env,txt}", "*.{pem,txt}",
                               "keys/*.KEY", "id_*"])
def test_glob_forms_are_secret(p):
    assert is_secret_path(p)


@pytest.mark.parametrize("p", ["*", "**/*", "*.*", "*.py", "src/**/*.ts", "*.{js,ts}", "README*"])
def test_plain_globs_are_not_secret(p):
    assert not is_secret_path(p)
```

`tests/test_claude_adapter.py`, appended (uses the file's `pre_tool` helper):
```python
@pytest.mark.parametrize("tool,inp", [
    ("Grep", {"pattern": "x", "glob": ".env*"}), ("Glob", {"pattern": "**/*.p?m"}),
    ("Bash", {"command": "cat .e*"}), ("Bash", {"command": "cat .en''v"}), ("Bash", {"command": 'cat "$(ls .env*)"'})])
async def test_secret_globs_and_quotes_denied(tool, inp):
    from workbench.providers.claude import deny_secrets
    out = await deny_secrets(pre_tool(tool, inp), "t1", {"signal": None})
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


async def test_plain_globs_still_run():
    from workbench.providers.claude import deny_secrets
    for tool, inp in [("Bash", {"command": "ls *"}), ("Glob", {"pattern": "src/**/*.ts"})]:
        assert await deny_secrets(pre_tool(tool, inp), "t1", {"signal": None}) == {}
```

`tests/test_slots.py`, appended:
```python
def test_worktree_names_never_collide(git_repo, home):
    a, b = plan_slot(git_repo, "a/b"), plan_slot(git_repo, "a__b")
    assert a.cwd != b.cwd and a.cwd.parent == b.cwd.parent
    assert plan_slot(git_repo, "Feat").cwd.name.lower() != plan_slot(git_repo, "feat").cwd.name.lower()


def test_existing_workbench_worktree_is_reused(git_repo, home):
    old = home / "worktrees" / "old-name"
    subprocess.run(["git", "-C", str(git_repo), "worktree", "add", "-b", "x/y", str(old), "HEAD"],
                   check=True, capture_output=True)
    assert plan_slot(git_repo, "x/y").cwd == old.resolve()


def test_failed_worktree_add_reports_git_stderr(git_repo, home):
    s = plan_slot(git_repo, "feature/x")
    s.cwd.mkdir(parents=True)
    (s.cwd / "junk").write_text("x")  # a non-empty target: git refuses
    with pytest.raises(RuntimeError, match="already exists"):
        ensure_slot(s, git_repo)
```

`tests/test_runner.py`, appended. Add `import sys` at the top.
```python
async def test_stop_kills_the_check_process_tree(runner, project, fake, tmp_path):
    marker = tmp_path / "child ran"
    child = tmp_path / "child.py"
    child.write_text(f"import pathlib, time\ntime.sleep(1.5)\npathlib.Path({str(marker)!r}).write_text('x')\n")
    parent = tmp_path / "parent.py"
    parent.write_text(f"import subprocess, sys\nsubprocess.Popen([sys.executable, {str(child)!r}]).wait()\n")
    write_pipeline(project, {"id": "c", "name": "C", "type": "check", "run": f'"{sys.executable}" "{parent}"'})
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: runner.snapshot(rid)["steps"][0]["status"] == "run")
    await asyncio.sleep(0.5)  # the parent has started its child
    await runner.stop(rid)
    await asyncio.sleep(2.5)
    assert not marker.exists()


async def test_start_refuses_when_agent_is_not_found(tmp_home, project):
    class Missing(FakeProvider):
        def available(self):
            return False, "claude not on PATH"

    r = make_runner(tmp_home, Missing({}))
    try:
        with pytest.raises(ValueError, match="Claude Code not found: claude not on PATH"):
            await r.start(project, PIPE, "t", None)
        assert r.store.runs(project) == []
    finally:
        await r.close()
```

`tests/test_pipeline_save_api.py`, appended. Add `import os, stat` at the top.
```python
@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_save_keeps_file_mode(api, project):
    key = open_(api, project)
    f = project / REL
    f.chmod(0o664)
    g = get(api, key).json()
    assert put(api, key, file=g["file"], yaml=g["yaml"], etag=g["etag"]).status_code == 200
    assert stat.S_IMODE(f.stat().st_mode) == 0o664
```

- [ ] **Step 2: Run** `uv run pytest tests/test_redact.py tests/test_claude_adapter.py tests/test_slots.py tests/test_runner.py tests/test_pipeline_save_api.py -q`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement**

`src/workbench/security.py`: add `import fnmatch` and replace `is_secret_path`:
```python
_GLOB = re.compile(r"[*?\[]")
# One name of each form _SECRET_NAME knows; a glob that could match one of them is a secret glob.
_SECRET_SAMPLES = (".env", ".env.local", "server.pem", "server.key", "cert.pfx", "id_rsa", "id_rsa.pub")


def _expand_braces(s: str, cap: int = 64) -> list[str]:
    """`a.{env,txt}` -> `a.env`, `a.txt`; at most `cap` results, the rest are checked as written."""
    out, todo = [], [s]
    while todo and len(out) < cap:
        x = todo.pop()
        m = re.search(r"\{([^{}]*,[^{}]*)\}", x)
        if m:
            todo += [x[:m.start()] + alt + x[m.end():] for alt in m.group(1).split(",")]
        else:
            out.append(x)
    return out + todo


def is_secret_path(path: str) -> bool:
    for p in _expand_braces(path):
        if _SECRET_NAME.search(p):
            return True
        name = re.split(r"[\\/]", p)[-1].lower()
        # a glob with at least one letter that could match a secret name; bare *, **, *.* stay allowed
        if _GLOB.search(name) and re.search(r"[a-z]", name) and any(fnmatch.fnmatchcase(s, name) for s in _SECRET_SAMPLES):
            return True
    return False
```

`src/workbench/providers/claude.py`, in `_touches_secret`, replace the Bash line:
```python
    if tool == "Bash":
        # quotes removed first, so `.en''v` and `".env"` read as .env; ponytail: no $'\x..' or variable expansion
        cmd = re.sub(r"[\"'`]", "", str(inp.get("command", "")))
        vals += re.split(r"[\s;|&<>()=]+", cmd)
```

`src/workbench/slots.py`: add `import hashlib`. Replace `_git`, add the two helpers, and change the end of `plan_slot`:
```python
def _git(path: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {(r.stderr or r.stdout).strip()}")
    return r


def _dir_name(branch: str) -> str:
    # readable part plus a hash of the exact name: "a/b" vs "a__b", or "Feat" vs "feat" on Windows, never share a folder
    return re.sub(r"[^A-Za-z0-9._-]+", "_", branch)[:40] + "-" + hashlib.sha1(branch.encode()).hexdigest()[:8]


def _worktree_of(project: Path, branch: str) -> Path | None:
    """A workbench worktree that already has this branch (also one named by the older rule)."""
    root, path = (app_home() / "worktrees").resolve(), None
    for line in _git(project, "worktree", "list", "--porcelain", check=False).stdout.splitlines():
        if line.startswith("worktree "):
            path = Path(line[9:]).resolve()
        elif line == f"branch refs/heads/{branch}" and path and path.is_relative_to(root):
            return path
    return None
```
```python
    if branch == current:
        return Slot(key, project, branch, False)
    cwd = _worktree_of(project, branch) or app_home() / "worktrees" / project_key(top) / _dir_name(branch)
    return Slot(key, cwd, branch, True)
```

`src/workbench/engine/steps.py`: add `import os, signal, subprocess`. In `check`, start the shell in its own session on POSIX, and kill the tree on cancel:
```python
        proc = await asyncio.create_subprocess_shell(
            step.run, cwd=run.cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            start_new_session=os.name != "nt")
        try:
            out, _ = await proc.communicate()
        except asyncio.CancelledError:
            _kill_tree(proc)
            raise
```
```python
def _kill_tree(proc) -> None:
    """The shell and everything the check command started (proc.kill() would leave the children running)."""
    if proc.returncode is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
```

`src/workbench/api.py`: add `import stat`. In `_write_atomic`, before `os.replace(tmp, f)`:
```python
        if f.exists():  # mkstemp makes the file 0600; keep the saved file's own mode
            os.chmod(tmp, stat.S_IMODE(f.stat().st_mode))
```
Move `AGENT_LABELS` to `pipeline.py`, below `AGENT_DIRS`, and import it in `api.py`.

`src/workbench/engine/runner.py` `start`: replace the unwired-agent loop.
```python
        for name in {s.agent or p.agent for s in flat_steps(p) if s.type in ("agent", "action")}:
            prov = self.providers.get(name)
            if prov is None:
                raise ValueError(f"{name} is not set up yet")
            ok, why = prov.available()
            if not ok:
                raise ValueError(f"{AGENT_LABELS[name]} not found: {why}")
```

- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass, including `test_start_with_unwired_agent_is_400`, which still says "codex is not set up yet".
- [ ] **Step 5: Commit** `fix: secret globs, collision-free worktrees, check process trees, keep file mode, agent check at start`

---

### Task 2: Resume a failed run, run again, stale asks [tier: opus]

**Files:**
- Modify: `src/workbench/engine/runner.py`, `src/workbench/engine/asks.py`, `src/workbench/engine/steps.py`
- Test: `tests/test_runner.py`: a new `# ---- resume ----` section, using that file's fixtures and helpers (`runner`, `tmp_home`, `project`, `fake`, `make_runner`, `write_pipeline`, `agent`, `ACTION`, `until`, `ask_of`, `status`, `PIPE`)

**Interfaces:**
- Consumes: Plan 1's `Runner` internals (`_open`, `_drive`, `_await_answer`, `_finish`, `_emit`, `_refresh`, `_step`), `AskRegistry`, and `graph.config_for`.
- Produces:
  - `AskRegistry.discard(ask_id) -> None`: forget one ask and cancel its future. No error if it is unknown.
  - `AskRegistry.is_open(ask_id) -> bool`.
  - `Runner._expire(r, ask_id, value=None) -> None`:
    - it emits `answer` (actor `workbench`) with `{ask_id, decision: "expired", note: None}`;
    - then it resolves the future with `value` when `value` is given, and otherwise discards the ask;
    - then it calls `_refresh(r)`.
  - `Runner.resume_station(run_id) -> {"id", "no", "name"} | None`:
    - only for runs whose status is `failed`;
    - it gives the first station in flat order whose status is `failed`, or else the first one not `done`;
    - for any other status it returns `None`.
  - `Runner.resume_from(run_id) -> None`. It raises `ValueError` with exactly one of:
    - "Only a failed run can be resumed.";
    - "Another run is using this folder or branch. Resume when it finishes.";
    - "This run can't be resumed. Run it again instead."
  - `Runner.run_again(run_id) -> int`. It calls `start(project, row.pipeline_file, row.title, row.branch)` with the default budget. It raises `ValueError("The run is still going.")` unless the run has ended.
  - A new event kind, `resumed`: actor `you`, `step_id` the station, data `{"from": <step id>}`.
  - Changed behaviour: a check_failed ask answered `stop` now ends the run `failed` **without** resuming the graph, so the checkpoint keeps the pending interrupt. In `_await_answer`, return a module sentinel `_FAILED`; `_drive` then calls `_finish(r, "failed")`.
- `resume_from` algorithm:
  1. The row must be `failed`.
  2. Take the slot: `if self.locks.acquire(row.slot_key, run_id): self.locks.remove(row.slot_key, run_id); raise ValueError(...)`.
  3. `r = await self._open(run_id)`, which replaces the ended `_Run`. Set `r.resume` to the sessions of the failed steps that have one, so a failed agent continues its session.
  4. Read `state = await r.graph.aget_state(config_for(run_id))`. The cases:
     - `state.interrupts`: one of them is the check_failed ask. Drive with `Command(resume={it.id: "retry"})` for that interrupt.
     - `not state.values`: the launch failed. Drive with `initial_state(run_id)`.
     - `state.next`: a node raised. Drive with `None`; LangGraph re-runs the failed tasks and keeps the writes of the siblings that succeeded.
     - otherwise: release the slot and raise "This run can't be resumed. Run it again instead."
  5. Before driving, emit `resumed` with the station from `resume_station`, set the run status to `running`, and start `_drive` as a task.

  On any error after step 2, release the slot: `_next_in`.
- Stale asks:
  - **Budget asked by both parallel branches.** In `Steps.agent`, once the budget check has passed (raised, or not needed), expire any still-open budget ask for this run and step: `R.asks.find(run.id, "budget", step.id)` → `R._expire`.
  - **After each `ainvoke` in `_drive`.** Expire every open ask of kind `gate`, `check_failed` or `budget` for this run whose `(kind, step)` is not in the returned interrupts. Permission asks are not interrupts, so they are left alone.
  - **Permission ask orphaned by steering.** In `Runner.message`, before `steer`, expire each open permission ask on that step with `value=("deny", None)`, so the SDK callback returns.
  - **Permission ask orphaned by cancelling.** In `Steps._asker`, wrap `await fut` in `try/finally`: `if R.asks.is_open(ask_id): R._expire(run, ask_id)`.

- [ ] **Step 1: Write failing tests** in `tests/test_runner.py`, resume section

```python
async def test_resume_from_failed_agent_reruns_that_step(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b"), ACTION)
    fake.script = {"b": [StepResult(False, "s-b", 0.01, 5, "", error="boom")]}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "failed")
    assert runner.resume_station(rid) == {"id": "b", "no": "02", "name": "B"}
    fake.script = {}
    await runner.resume_from(rid)
    await until(lambda: status(runner, rid) == "done")
    assert [(r.step_id, r.resume_session) for r in fake.requests] == [("a", None), ("b", None), ("b", "s-b"), ("m", None)]
    ev = [e for e in runner.store.events(rid) if e.kind == "resumed"]
    assert ev[0].actor == "you" and ev[0].step_id == "b" and ev[0].data == {"from": "b"}

async def test_resume_from_failed_check_retries_the_check(runner, project, fake, tmp_path):
    flag = tmp_path / "ok"
    chk = tmp_path / "chk.py"
    chk.write_text(f"import pathlib, sys\nsys.exit(0 if pathlib.Path({str(flag)!r}).exists() else 1)\n")
    write_pipeline(project, agent("a"), {"id": "c", "name": "C", "type": "check", "run": f'"{sys.executable}" "{chk}"'})
    rid = await runner.start(project, PIPE, "t", None)
    ask = await until(lambda: ask_of(runner, rid, "check_failed"))
    await runner.answer(rid, ask["ask_id"], "stop")
    await until(lambda: status(runner, rid) == "failed")
    assert runner.resume_station(rid)["id"] == "c"
    flag.touch()
    await runner.resume_from(rid)
    await until(lambda: status(runner, rid) == "done")
    assert [r.step_id for r in fake.requests] == ["a"]        # the agent before the check is not re-run

async def test_resume_from_refuses_unless_failed(runner, project, fake): ...    # finished run → ValueError "Only a failed run can be resumed."
async def test_resume_from_busy_slot_is_refused(runner, project, fake): ...     # failed r1; r2 waits at its gate on the same slot → ValueError "Another run is using…"; r1 still failed, queue_position 0
async def test_resume_after_restart(tmp_home, project): ...                    # fail in runner A, close A; runner B: recover() leaves it failed; B.resume_from → done; requests on B: the failed step and after only
async def test_run_again_starts_a_new_run(runner, project, fake): ...         # r1 done → r2 = run_again(r1): new id, same title/pipeline_file/branch, budget 5.0; reaches its gate; run_again on a waiting run → ValueError "The run is still going."
```

Stale asks, same file:
```python
async def test_budget_asked_by_both_branches_leaves_no_stale_card(runner, project, fake):
    write_pipeline(project, agent("a"), {"parallel": [agent("b"), agent("c")]})
    fake.script = {"a": [StepResult(True, "s-a", 0.12, 10, "ok")], "c": [MVN]}
    rid = await runner.start(project, PIPE, "t", None, budget_usd=0.10)
    await until(lambda: len([p for p in runner.snapshot(rid)["pending"] if p["kind"] == "budget"]) == 2)
    first = runner.snapshot(rid)["pending"][0]
    await runner.answer(rid, first["ask_id"], "raise")
    await until(lambda: ask_of(runner, rid, "permission"))
    assert [p["kind"] for p in runner.snapshot(rid)["pending"]] == ["permission"]
    decisions = {e.data["ask_id"]: e.data["decision"] for e in runner.store.events(rid) if e.kind == "answer"}
    assert sorted(decisions.values()) == ["expired", "raise"]

async def test_message_during_permission_ask_expires_it(runner, project, fake):
    fake.script = {"a": [MVN]}
    rid = await runner.start(project, PIPE, "t", None)
    perm = await until(lambda: ask_of(runner, rid, "permission"))
    await runner.message(rid, "a", "skip that, use gradle")
    await until(lambda: ask_of(runner, rid, "gate"))
    assert ask_of(runner, rid, "permission") is None
    assert {"ask_id": perm["ask_id"], "decision": "expired", "note": None} in [
        e.data for e in runner.store.events(rid) if e.kind == "answer"]

async def test_stopped_permission_ask_is_expired_not_left_open(runner, project, fake): ...  # stop while asking → that ask's answer decision is "expired"; pending []
```

- [ ] **Step 2: Run** `uv run pytest tests/test_runner.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** the interfaces above.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass, including Plan 1's recover and send-back tests.
- [ ] **Step 5: Commit** `feat: resume a failed run from its station, run again, expire stale asks`

---

### Task 3: Storage and transcript retention [tier: sonnet]

**Files:**
- Modify: `src/workbench/store.py`, `src/workbench/engine/runner.py` (`_finish`), `src/workbench/api.py` (lifespan)
- Test: `tests/test_store.py`, `tests/test_runner.py` (resume section)

**Interfaces:**
- Consumes: Task 2's `resume_from`; `AsyncSqliteSaver`'s tables `checkpoints(thread_id, checkpoint_ns, checkpoint_id, …)` and `writes(thread_id, checkpoint_ns, checkpoint_id, …)`, where the thread_id is `str(run_id)`.
- Produces:
  - `Store`:
    - a new table `settings(key TEXT PRIMARY KEY, value TEXT)`, holding JSON values;
    - `get_setting(key: str, default)` and `set_setting(key: str, value) -> None`;
    - `TRANSCRIPT_DAYS = "transcript_days"`, default `30`.
  - `Store.storage_bytes(project)` now adds `SUM(LENGTH(data))` over the events of the project's runs to the transcript file sizes.
  - `store.retention_pass(store) -> int` (sync). It calls `purge_transcripts(get_setting(TRANSCRIPT_DAYS, 30))` and returns the count.
  - `async store.retention_loop(store, every_s: float = 6 * 3600)`. It runs `asyncio.to_thread(retention_pass, store)` at start and then every `every_s`, and logs nothing.
  - `create_app`'s lifespan starts `retention_loop` as a task when `svc.store` is set, and cancels it on shutdown.
  - `Runner._prune_checkpoints(run_id) -> None`, async. `_finish` awaits it after the status is set, for done, failed and stopped alike.
    - It deletes this thread's `checkpoints` and `writes` rows except the latest checkpoint, which is `MAX(checkpoint_id)`; uuid6 ids sort by time. The latest checkpoint's writes are kept.
    - It commits on `self._conn`, and does nothing when `_conn` is `None`.

- [ ] **Step 1: Write failing tests**

```python
def test_settings_roundtrip(tmp_path):
    s = Store(tmp_path)
    assert s.get_setting("transcript_days", 30) == 30
    s.set_setting("transcript_days", 7)
    assert Store(tmp_path).get_setting("transcript_days", 30) == 7

def test_retention_pass_uses_the_setting(store, tmp_path): ...     # two transcripts, mtimes 10 and 3 days old; setting 7 → returns 1, the 3-day one stays
def test_storage_counts_transcripts_and_events(store, tmp_path): ... # one run: +1 event → storage grows by len(json data); another project's run is not counted
def test_app_runs_retention_at_startup(home): ...                   # old transcript present; with TestClient(create_app(... Services(store))) it is gone within 2 s
```
In `tests/test_runner.py`, resume section:
```python
async def test_finished_run_keeps_only_latest_checkpoint(runner, project, fake, tmp_home): ...
    # run with a gate → approve → done; sqlite3 on checkpoints.sqlite: COUNT(*) FROM checkpoints WHERE thread_id=str(rid) == 1
async def test_failed_run_resumes_after_prune(runner, project, fake, tmp_home): ...
    # as test_resume_from_failed_agent_reruns_that_step, asserting the count is 1 before resume_from, then done
```

- [ ] **Step 2: Run** `uv run pytest tests/test_store.py tests/test_runner.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** The settings get and put go through `_q` under the store lock. Keep `purge_transcripts` as it is.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: transcript retention job, storage used, prune finished runs to their latest checkpoint`

---

### Task 4: Audit lines, run summaries, history and home APIs [tier: sonnet]

**Files:**
- Create: `src/workbench/audit.py`, `tests/test_audit.py`
- Test: `tests/test_api.py` (a new `# ---- history and home ----` section, using that file's fixtures and `Live` harness)
- Modify: `src/workbench/engine/runner.py` (`summary`), `src/workbench/store.py` (`recent_runs`, `projects()` + `first_opened`), `src/workbench/bus.py`, `src/workbench/api.py`

**Interfaces:**
- Consumes: Task 2 (`resume_station`, `resume_from`, `run_again`, the `resumed` event); Task 3 (settings, `storage_bytes`); `Runner.snapshot`; `AGENT_LABELS`.
- Produces:
  - `audit.audit_lines(events: list[Event], steps: list[dict]) -> list[dict]`.
    - `steps` are `snapshot()["steps"]` items.
    - Each line is `{ts, cls: "you"|"agent"|"sys"|"bad", who, text, note}`, in event order.
    - `S` is `<no> <name>` of the event's step. An unknown step id shows as the id. *(ponytail: names come from the pipeline file as it is now; the snapshot has no per-run copy.)*
  - `Runner.summary(run_id) -> dict`, built from `snapshot`:
    `{id, title, pipeline_file, branch, status, started_at, ended_at, cost_usd, mini, ask, running, resume_from}`.
    - `mini` has one character per station in flat order: `d` done, `r` run, `a` ask, `w` wait, `f` failed. On an ended run, `r` and `a` read as `w`.
    - `ask` is the oldest pending ask as `{ask_id, kind, step_id, no, name, tool}` (`tool` is `payload.tool` or null), or null.
    - `running` lists `[{no, name}]` for the stations whose status is `run`.
    - `resume_from` is `resume_station(run_id)`.
  - `Store.recent_runs(limit: int) -> list[RunRow]`, newest first. `projects()` items gain `first_opened`.
  - `EventBus.subscribe_all()`: one subscription that receives every run's events.
  - Routes. They are `async def`, on the loop, because they read runner state:

    | Route | Returns |
    |---|---|
    | `GET /api/projects/{key}/runs` | `{runs: [summary] (newest 100), storage_bytes, transcript_days}` |
    | `GET /api/runs/{id}/audit` | `[line]` |
    | `GET /api/home` | `{lines: [{key, name, path, line_index, git, pipelines: [{file, name, default, agent}], run: summary \| null}], recent: [line + {project: name \| null}]}` |
    | `GET /api/settings` | `{transcript_days}` |
    | `PUT /api/settings` | body `{transcript_days: int, 1..3650}` → `{transcript_days}`; anything else is 422 |
    | `POST /api/runs/{id}/resume-from` | `{ok: true}`; a `ValueError` is 409 with its message |
    | `POST /api/runs/{id}/again` | `{run_id, queue_position}`; a `ValueError` is 409 |
    | `GET /api/events` | SSE of every run's events whose kind is `ask`, `answer`, `run_status`, `step_status`, `run_started` or `resumed`; live only, no replay; `ping=15` |

  - Route and payload details:
    - Declare `resume-from` and `again` **before** the `/api/runs/{run_id}/{action}` route.
    - `_SSE_ROUTE` also matches `/api/events`.
    - `_sse` bodies gain `run_id`.
  - Home rules:
    - The project order is `store.projects()`.
    - `git` is true when the project folder or a parent holds `.git`.
    - `run` is, in order of preference: the newest run with status `waiting`; else the newest active run; else the newest run; else null.
    - `recent` takes the audit lines of `store.recent_runs(10)`, each tagged with its project name. Add one line per project at `first_opened`: `sys`, `Workbench`, `Opened <name>`, plus ` (no git repository, which is fine)` when there is no git. Sort newest first and keep 8.
- Audit copy. These exact strings are the spec for `audit_lines`:

  | Event | cls | who | text | note |
  |---|---|---|---|---|
  | `run_started` | sys | Workbench | `Run started from <file name>` | |
  | `resumed` | you | You | `Resumed the run from S` | |
  | `step_status` done, agent or action | agent | agent label | `S finished` | |
  | `step_status` done, check | sys | Workbench | `S passed` | |
  | `step_status` failed | bad | Workbench | `S failed` | |
  | `ask` gate | sys | Workbench | `S is waiting for you` | |
  | `ask` permission | sys | Workbench | `S asked to run <command>` (Bash), else `S asked to use <tool>` | |
  | `ask` budget | sys | Workbench | `The run has used its $<budget> budget` | |
  | `answer` by you: gate approve | you | You | `Approved S` | the note |
  | gate send_back | you | You | `Sent S back to <target no> <target name>` | the note |
  | permission allow_once | you | You | `Allowed once: <command or tool> (S)` | |
  | permission always | you | You | `Allowed <first word or tool> for this project (S)` | |
  | permission deny | you | You | `Didn't allow <first word or tool> (S)` | |
  | check_failed retry / stop | you | You | `Retried S` / `Stopped the run at S` | |
  | budget raise / stop | you | You | `Allowed $5.00 more` / `Stopped the run at its budget` | |
  | `message` | you | You | `<text> (S)` | |
  | `reply` | agent | agent label | the text, cut to 200 characters | |
  | `error` | bad | Workbench | the message | |
  | `run_status` paused / running after paused | sys | Workbench | `Run paused` / `Run resumed` | |
  | `run_status` done / stopped | sys | Workbench | `Run finished` / `Run stopped` | |
  | `run_status` failed | bad | Workbench | `Run failed at S` (the last failed step), else `Run failed` | |

  Every other event is skipped: `ask` check_failed, answers not by you, `tool`, `text`, `thinking`, `usage`, `session`, and `run_status` queued, waiting or running.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_audit.py: pure, hand-built Event lists
def test_gate_answers_carry_notes(): ...      # approve with note → {"cls":"you","who":"You","text":"Approved 02 G","note":"lgtm"}; send_back → "Sent 02 G back to 01 A"
def test_permission_lines(): ...              # ask → "01 A asked to run mvn -q test"; always → "Allowed mvn for this project (01 A)"
def test_skips_noise_and_workbench_answers(): ...  # tool/text/usage/expired answer → no lines
def test_run_status_lines(): ...              # paused→"Run paused", running→"Run resumed", failed after b failed → "Run failed at 02 B"

# tests/test_api.py, history and home section: its fixtures (fake, project, api, open_project) and Live harness
def test_project_runs_summaries(api, project): ...
    # r1: approve its gate → done; r2: waits at its gate. GET runs → [r2, r1]
    # r2: mini "daww", ask {kind: "gate", no: "02", name: "G"}; r1: mini "dddd", ask null, resume_from null
    # storage_bytes > 0, transcript_days 30
def test_audit_route(api, project): ...       # after r1: texts start ["Run started from p.yaml", "01 A finished", "02 G is waiting for you", "Approved 02 G"]
def test_home_prefers_waiting_run_and_counts_line_once(api, git_repo): ...
    # pipeline in git_repo; r1 on branch "b1" waits at its gate; r2 on "b2" finishes after its gate is approved
    # → one line, run.id == r1, run.ask.kind "gate", git true
def test_home_recent_has_opened_line_for_non_git_folder(api, project): ...  # "Opened my project (no git repository, which is fine)"
def test_settings_get_put(api): ...           # 30; PUT 7 → 7; PUT 0 → 422
def test_resume_from_and_again_routes(api, project): ...   # resume-from on a done run → 409 "Only a failed run can be resumed."; again → 200 with a new run_id
def test_global_stream_carries_every_run(home, fake, tmp_path): ...  # Live server; stream /api/events?t=; runs in two projects → run_status events from both run ids, each body has run_id
```
Also extend `test_query_token_is_accepted_only_on_the_events_route`: `/api/events?t=wrong` → 401.

- [ ] **Step 2: Run** `uv run pytest tests/test_audit.py tests/test_api.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `bus.py`, `subscribe_all` registers under the key `None`, and `publish` also feeds `self._subs.get(None, ())`. *(ponytail: `summary` and `audit` rescan each run's events, so home costs about 10 scans; keep running totals if this gets slow.)*
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: audit timeline, run summaries, home and history APIs, global event stream`

---

### Task 5: History and audit view [tier: sonnet]

**Files:**
- Create: `web/src/history/mini.tsx`, `web/src/history/when.ts`, `web/src/history/HistoryView.tsx`, `web/src/history/history.css`, `web/src/history/when.test.ts`, `web/src/history/HistoryView.test.tsx`
- Modify: `web/src/api.ts`, `web/src/App.tsx` (`hist` view only; Task 6 reworks the rest)

**Interfaces:**
- Consumes: Task 4's routes and JSON.
- Produces:
  - In `api.ts`:
    - the types `RunSummary` (fields as Task 4's `summary`, with `status: RunStatus` and `ask.kind: AskKind` from `run/reducer.ts`), `AuditLine` and `HomeJson`;
    - the calls `getProjectRuns(key)`, `getAudit(runId)`, `getHome()`, `getSettings()`, `putSettings(body)`, `resumeFrom(runId)` and `runAgain(runId)`.
  - `<Mini states={string} line={LineName} width={number} />` is a port of the prototype's `mini()`. It is an SVG with `class="mini"` and a `--lc` of the line colour. The track is solid between two stations when the left one is `d` and the right one is `d`, `r` or `a`. `r` and `a` get the ping circles `.p` and `.pa`, `f` is filled ink, and `w` is a `rule-2` ring. It is `aria-hidden`.
  - `when.ts`:
    - `when(ts, now)`: "Today 10:08", "Yesterday 16:40", "Mon 14:20" within 6 days, else "12 Nov 14:20";
    - `ago(ts, now)`: "just now", "5 min ago", "2 h ago", "yesterday", "3 days ago";
    - `dayWord(ts, now)`: "today", "yesterday", "Friday", or "12 Nov";
    - `fmtBytes(n)`: "820 KB", "3.4 MB", "38 MB".

    All times use the 24-hour clock in the local time zone.
  - `<HistoryView project={Project} tick={number} onOpenRun={(runId) => void} />`. `tick` changes on every global stream event (Task 6), so the view refetches.
- Screen, from the prototype's `data-v="hist"` markup and `renderHist`:
  - **Header.** Crumbs "<project> / **History and audit**", the h2 "History and audit", and a filter of All, Not finished and Finished (`aria-pressed`). Finished means `done` or `stopped`; everything else is Not finished.
  - **Runs table** (`.tblwrap`, with its own horizontal scroll).
    - Each row shows:
      - **Run:** "Run <id> · <title>" in bold;
      - **Progress:** `<Mini width=92>`;
      - **Started:** `when(started_at)`, and under it "<fmtT(duration)> long";
      - **Cost:** "$x.xx";
      - **Outcome:** the chip.
    - A row is selected by click or Enter; it is a focusable `tr` with `aria-selected`. The first row is selected by default.
    - The foot reads "<n> runs since <dayWord(oldest)> · $<sum> in total", counted over all runs, not just the filtered ones.
    - When there are no runs: "No runs on this line yet."
  - **Outcome chip** (`.oc <cls>`):

    | Status | Class | Text |
    |---|---|---|
    | done | `ok` | Finished |
    | running | `run` | Running |
    | waiting | `ask` | Your turn |
    | paused | `stop` | Paused |
    | queued | `stop` | Queued |
    | stopped | `stop` | Stopped |
    | failed | `fail` | Failed at <resume_from.no>, or Failed |

  - **Audit panel.**
    - Head h3 "Run <id> · <title>", small "<file name> · started <when> by you".
    - Actions:
      - active runs: "Open run" (primary);
      - failed: "Resume from <no> <name>" (primary) and "Open run";
      - done or stopped: "Open run" (primary) and "Run again".
    - Resume calls `resumeFrom`, then `onOpenRun(id)`. Run again calls `runAgain`, then `onOpenRun(new id)`. A 409 message shows in `.err` above the actions.
    - The timeline is `ol.tl`. Each line is `li.t-<cls>`: `<time>` HH:MM, `i.dot`, then `.who`, the text, and the `q` note.
  - **Store line.** "Storage for this project: <fmtBytes>" and "Transcripts kept" followed by a `<select aria-label="How long to keep transcripts">` with the options 7, 14, 30 and 90 days. A change calls `putSettings`.
  - Port the prototype's CSS for `.hbody` (`minmax(0,1fr) 340px`, stacking at 1180px or less), `.runs table`, `.oc.*`, `.ahead`, `.tl`, `.store` and `.mini`.

- [ ] **Step 1: Write failing tests**

```ts
test("when/ago/dayWord/fmtBytes", () => { ... })   // fixed now; 820*1024 → "820 KB", 3.4*2**20 → "3.4 MB", 38*2**20 → "38 MB"
test("lists runs with mini map, cost and outcome", async () => { ... })  // mock runs: waiting, failed (resume_from 08 Run tests), done → chips "Your turn" (.oc.ask), "Failed at 08" (.oc.fail), "Finished"; foot "3 runs since … · $x in total"
test("filters Not finished and Finished", async () => { ... })
test("failed run offers Resume from its station and opens it", async () => { ... })  // click "Resume from 08 Run tests" → POST /resume-from, onOpenRun(26)
test("finished run offers Run again", async () => { ... })    // POST /again → onOpenRun(new id)
test("audit shows who, text and note", async () => { ... })   // "Approved 05 Spec review" with q "Retry only on 503, not on 504."
test("retention select saves the setting", async () => { ... }) // change to 7 → PUT /api/settings {transcript_days: 7}
test("no red outside your turn", async () => { ... })          // the fail chip has no signal-red class or style
```

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `App`, the Shell's "History and audit" nav shows `<HistoryView>` for that project, and "Open run" opens `RunView` with the same `choose()` the start card uses.
- [ ] **Step 4: Run** `npm --prefix web test` and `npx --prefix web tsc --noEmit -p web`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): history and audit view`

---

### Task 6: All lines home, global stream, sidebar foot [tier: sonnet]

**Files:**
- Create: `web/src/home/useHome.ts`, `web/src/home/status.ts`, `web/src/home/status.test.ts`, `web/src/home/HomeView.tsx`, `web/src/home/HomeView.test.tsx`, `web/src/home/ProjectPage.tsx`
- Delete: `web/src/home/OpenProject.tsx`. Its start card and pipelines card move **verbatim** into `ProjectPage.tsx` (same JSX, state and copy), so Task 9 can patch them.
- Modify: `web/src/App.tsx`, `web/src/shell/Shell.tsx`, `web/src/shell/shell.css`, `web/src/home/home.css`

**Interfaces:**
- Consumes: Task 4's `/api/home` and `/api/events`; Task 5's `Mini`, `when`, `ago` and the api types; `getAgents()`.
- Produces:
  - `useHome(): { home: HomeJson | null; conn: "live" | "reconnecting" | "offline"; tick: number; refresh: () => void }`.
    - It opens one `EventSource("/api/events?t=…")`.
    - Each message bumps `tick` and schedules one `refresh()` 250 ms later, collapsing bursts into one.
    - `onopen` sets `live` and calls `refresh()`.
    - An error while CONNECTING sets `reconnecting`. When CLOSED it reopens after 3000 ms, as `useRun` does.
    - After 30 s without being open, `conn` is `offline`.
    - It also refreshes on `window` `focus`.
  - `homeStatus(line, now): { cls: "red" | "blue" | "ok" | ""; words: string; sub: string; createPipeline: boolean }`:

    | Case | cls | words | sub |
    |---|---|---|---|
    | run.ask gate | red | Your turn | `<no> <name> is ready for your sign-off` |
    | run.ask permission | red | Your turn | `<no> <name> is asking to run a command` (tool Bash or null), else `… is asking to use <tool>` |
    | run.ask check_failed | red | Your turn | `<no> <name> failed` |
    | run.ask budget | red | Your turn | `<no> <name> has used the run's budget` |
    | running | blue | Running | `<first running no> <name> · <fmtT> so far`, or `<fmtT> so far` |
    | paused | "" | Paused | `Run <id> is paused` |
    | queued | "" | Queued | `Waits for the folder to be free` |
    | done | ok | `Finished <ago>` | `$x.xx` |
    | stopped | "" | `Stopped <ago>` | `$x.xx` |
    | failed | "" | Failed | `Stopped at <no> <name>`, or `Open History to see why` |
    | no run, no pipelines | "" | Ready | `Add a pipeline to start a run`; createPipeline true |
    | no run, has pipelines | "" | Ready | `Start a run from Pipelines` |

    `fmtT` counts from `started_at` to now.
  - `<HomeView home onOpenRun(key, runId) onOpenProject(key) onCreatePipeline(key) onOpened(project) />`:
    - **Header:** the existing "Open a folder…" form, the h2 "All lines", and the sumline. The sumline is `<span class="r"><b>n</b> needs you</span>` (only when n > 0), `<b>n</b> running`, and `<b>n</b> lines open` ("line open" when there is one).
    - **Rows:** lines that need you first, then running ones, then the rest, stable within each group. A row is `.lrow` (`.need` when red) with `data-line` set to its line colour:
      - `.who`: the bullet letter, the name, and the path in mono;
      - `.mid`: the title "Run <id> · <title>" or "No runs yet", `<Mini width=min(330, n*30)>` when there is a run, and the tag chips [agent label of the default (or first) pipeline, or "Claude Code"; "git" or "no git"; the default pipeline's file stem, or "no pipeline yet"];
      - `.stt <cls>`: `<b>` words, `<small>` sub, and a "Create a pipeline" `.sbtn` when `createPipeline`;
      - `.go`: the chevron.
    - **Clicks:** clicking a row (or Enter on it, as `role="button"`) opens the row's run, or else the project page. The `.sbtn` stops propagation and opens a new pipeline in the editor.
    - **Recent:** a panel "Recent across all lines" with `ol.tl`. Each line's time is HH:MM today and `when()` otherwise, and its `.who` is "<who> · <project>" (just "Workbench" when project is null).
  - `Shell` gains a `foot?: ReactNode` prop, rendered as `.foot` at the bottom of the sidebar; in the rail it shows the dot only. `Line.yourTurn` and the "All lines" count come from `home`: a line needs you when `run.ask` is set.
  - `<ShellFoot conn agents />`, inside `Shell.tsx`:
    - `conn` reconnecting: an ink-3 dot and "Reconnecting…";
    - offline: "Can't reach Workbench. Is it still running in your terminal?";
    - otherwise, for claude-code from `getAgents()`: a green dot and "Claude Code connected", or an ink-3 dot and "Claude Code not found".
- `App` navigation:
  - "All lines" opens `HomeView`.
  - A line in the sidebar, or "Current run", opens that line's `run`, or the project page when it has none.
  - "History and audit" opens `HistoryView` with `tick`.
  - "Pipelines" and "Project settings" open `ProjectPage`.
  - The editor works as today.
  - Keep the `dirty` and `pending` unsaved-changes guard, with those state names, and the sessionStorage "workbench.run" restore.
  - `ProjectPage` and `HistoryView` take `tick` and refetch on it.

- [ ] **Step 1: Write failing tests.** Stub `EventSource` with a controllable class (`instances`, `emit(data)`, `fail(readyState)`, `open()`) and mock `fetch`, as in `EditorView.test.tsx`.

```ts
test("homeStatus copy", () => { ... })               // one assertion per table row above
test("home lists lines with need-you first and counts them", async () => { ... })  // 3 lines, the 2nd has ask → first .lrow has .need; sumline "1 needs you"; "All lines" pill "1"; sidebar line pill "Your turn" on that line only
test("a line without pipelines offers Create a pipeline", async () => { ... })     // click → editor opens with file null; row click is not triggered
test("row opens its run, or the project page when it has none", async () => { ... })
test("recent activity shows who and project", async () => { ... })   // "You · broker-buddy", "Approved 05 Spec review on run 27"
test("shows reconnecting and refreshes on reconnect", async () => { ... })
  // fail(CONNECTING) → "Reconnecting…"; advance 30 s → "Can't reach Workbench. Is it still running in your terminal?"; open() → "Claude Code connected" and GET /api/home called again
test("an event refetches home once per burst", async () => { ... })  // 5 emits within 250 ms → 1 extra GET /api/home
test("sidebar foot says Claude Code not found when unavailable", async () => { ... })
```

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement.** Port the prototype's `.lrow` grid (`250px 1fr 290px 34px`; at 1180px or less, `1fr auto` with `.mid` and `.stt` spanning), `.stt.*`, `.sbtn`, `.tags`, `.chip` and `.sumline .r b { color: var(--signal-red-text) }` into `home.css`, and `.foot` into `shell.css`. Delete `OpenProject.tsx` once nothing imports it.
- [ ] **Step 4: Run** `npm --prefix web test` and `tsc`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): All lines home, global event stream, sidebar connection foot`

---

### Task 7: Alerts: toast, notification, sound, tab title [tier: sonnet]

**Files:**
- Create: `web/src/shell/alerts.ts`, `web/src/shell/useAlerts.ts`, `web/src/shell/Toast.tsx`, `web/src/shell/useAlerts.test.tsx`
- Modify: `web/src/shell/useTabAlert.ts` (+ test), `web/src/shell/Shell.tsx` (`ShellFoot` mute button), `web/src/shell/shell.css`, `web/src/App.tsx`, `web/src/run/RunView.tsx` and `web/src/home/ProjectPage.tsx` (both drop their `useTabAlert` call)

**Interfaces:**
- Consumes: Task 6's `useHome().home` and the current screen in `App`.
- Produces:
  - `askAlert(ask): { title: string; sub: string }`:

    | Ask | title | sub |
    |---|---|---|
    | permission | `<name> needs you` | `Asking to run a command` (Bash or null), else `Asking to use <tool>` |
    | gate | `Ready for your <name in lower case>` | `Waiting for your decision` |
    | check_failed | `<name> failed` | `Retry it or stop the run` |
    | budget | `The run has used its budget` | `Allow $5.00 more or stop it` |

  - `alertsOn(): boolean` and `setAlertsOn(on: boolean)`. These use localStorage `"workbench.alerts"`, where `"off"` means muted; the default is on. Every access is in try/catch.
  - `beep(): void`: WebAudio, an 880 Hz sine for 120 ms, then 660 Hz for 160 ms, gain 0.08. It does nothing without an `AudioContext`.
  - `notify(title, body, tag): void`: `new Notification(title, { body, tag })` only when the permission is `"granted"`.
  - `useAlerts({ lines, onRunView, openRun, deps = { beep, notify, hidden: () => document.hidden } })` returns `{ toast, dismiss }`:
    - On the first `lines` it sees, it records every `run.ask.ask_id` as seen and alerts nothing.
    - On each later update, each unseen `ask_id` is marked seen, and then:
      - if `!onRunView`, `toast = { no, title, sub, runId, key }`, and it hides after 4200 ms;
      - if `deps.hidden()` and `alertsOn()`, call `beep()` and `notify(title, sub, ask_id)`.
  - `<Toast toast onReview />`:
    - It copies the prototype's `.toast` markup and CSS: `role="status"`, a red bullet with the station number, `<b>` title, `<span>` sub, and the button "Review".
    - It is absolute at the top right of `.main` and slides in with `var(--ease)`.
    - Review opens that run and dismisses the toast.
  - `useTabAlert(count: number, title: string)`. While `count > 0`, the title is `` `(${count}) Your turn · Workbench` ``. `App` is now the only caller: count is the lines that need you; the title is `Run <id> · Workbench` (or `Done · Run <id> · Workbench`) on a run view, and "Workbench" elsewhere.
  - `ShellFoot` gains a button "Alerts on" / "Alerts muted" (`aria-pressed`). Turning it on calls `Notification.requestPermission()` when the permission is `"default"`.
- Ruling: there is no toast while any run view is on screen, which keeps it off the Pause and Stop buttons. The sidebar pill and the tab title still show the ask.

- [ ] **Step 1: Write failing tests** (fake timers; stubbed `Notification` and `AudioContext`)

```ts
test("askAlert copy", () => { ... })                                   // one per row
test("alerts once per new ask and respects mute", () => { ... })
  // initial lines with ask a1 → nothing; update adds a2 while hidden → beep 1, notify 1 ("Ready for your sign-off", tag a2); same lines again → still 1
  // setAlertsOn(false) + a3 → toast yes, beep/notify no
test("toast only away from a run view, hides after 4.2 s", () => { ... }) // onRunView true → no toast; false → toast; advance 4200 → gone
test("Review opens the run", () => { ... })
test("tab title counts lines that need you", () => { ... })            // useTabAlert(2, "Workbench") → "(2) Your turn · Workbench", favicon alert; 0 → "Workbench"
```

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm --prefix web test` and `tsc`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): your-turn toast, notification with sound, mute, tab title count`

---

### Task 8: Line map and step panel polish [tier: sonnet]

**Files:**
- Create: `web/src/run/StationCard.tsx`
- Modify: `web/src/lineMap/layout.ts`, `web/src/lineMap/LineMap.tsx`, `web/src/lineMap/lineMap.css`, `web/src/run/reducer.ts`, `web/src/run/RunView.tsx`, `web/src/run/StepPanel.tsx`, `web/src/run/run.css`
- Test: `web/src/lineMap/layout.test.ts`, `web/src/run/reducer.test.ts`, `web/src/run/StationCard.test.tsx`, `web/src/run/StepPanel.test.tsx`

**Interfaces:**
- Consumes: Plan 1's `layout`, `LineMap`, `applyEvent` and `StepPanel`.
- Produces:
  - `layout()` loops become `Loop = Path & { y: number; label: boolean }`.
    - Loops that share a target are sorted by gate x, the furthest first (k = 0).
    - Loop k flies at `y = LOOP_Y + 10k`, and enters the target `8k` px to the right of its centre (for the diagonal join too).
    - Only k = 0 has `label: true`.
  - `StationIn.loopOn?: boolean`, set on the gate. `LineMap` gives that loop `rw on` and its label `rwl on` (orange, flowing backwards, as the prototype's `.rw.on`). In edit mode the loop stays ink.
  - `RunUI.reworking: string[]`, the gate ids.
    - A gate is added on an `answer` by you with decision `send_back`.
    - It is removed when the gate's `on_send_back` target gets `step_status` done or failed, and all are cleared when the run ends.
    - `RunView` sets `loopOn` from it.
  - `LineMap` gains `onHover?: (id: string | null, el: SVGGElement | null) => void`. It fires on mouseenter and focus with the station, and on mouseleave and blur with null. It is not used in edit mode.
  - `<StationCard step el />` is a port of `showTip()`, `position: fixed` (never clipped by the map's scroller):
    - Position: `left = clamp(8, centre − 122, innerWidth − 252)`, `top = station bottom + 12`. The card is 244px wide, `--shadow-float`, radius 12px, `pointer-events: none`.
    - Content:
      - `h6`: a bullet (red when the step is `ask`) and the name;
      - `p`: the state, one of "Done", "Working", "Waiting for you", "Not started" or "Failed";
      - `dl`: "Agent" (agent and action steps only, `agentName`), "Time" (`fmtT`, or "–"), "Cost" (`usd`, or "–"), "Tokens" (`x.xk`, or "–");
      - `p.hintl`: "Click to open this step".
    - It is hidden while the step panel for that station is open, and under `@media (hover: none)`.
  - `StepPanel` replay:
    - On the Transcript tab of a `done` step that is not a gate and has items, a `button.rp` "Replay" (with the replay icon from the prototype) sits after the tabs.
    - Clicking it hides every row, then reveals one more every 380 ms until all are shown. Clicking again restarts.
    - Switching tab or step stops it.

- [ ] **Step 1: Write failing tests**

```ts
test("loops to the same target fly at different heights and only the outer one is labelled", () => { ... })
  // stations a, g1 (backTo a), b, g2 (backTo a) → loops for g2 then g1: y [16, 26], label [true, false], d differs
test("send back lights the loop until the target finishes", () => { ... })
  // answer send_back on sign-off → reworking ["sign-off"]; step_status implement done → []
test("active loop is drawn orange", () => { ... })   // LineMap with loopOn → path.rw.on and text.rwl.on
test("hovering a station shows its card", () => { ... })
  // RunView or LineMap+StationCard: mouseEnter on "06 Implement" → "Working", "Agent", "Claude Code", "Click to open this step"; mouseLeave → gone
test("replay reveals a finished step's transcript one row at a time", () => { ... })
  // fake timers: 3 rows; click Replay → 0 rows; +380 → 1; +760 → 3; Replay button absent for a running step and for gates
```

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement.** Port the `.tip` CSS (prototype lines 179–185) and the `.rp` tab-button style.
- [ ] **Step 4: Run** `npm --prefix web test` and `tsc`. Expected: PASS, including Plan 1's LineMap and layout tests.
- [ ] **Step 5: Commit** `feat(web): station card, orange active send-back loop, separate loops, step replay`

---

### Task 9: Editor discard bar and missing-agent notice [tier: haiku]

**Files:**
- Modify: `web/src/editor/EditorView.tsx`, `web/src/App.tsx`, `web/src/home/ProjectPage.tsx`
- Test: `web/src/editor/EditorView.test.tsx`, `web/src/home/ProjectPage.test.tsx` (create)

**Interfaces:**
- Consumes: `EditorView`'s `dirty` and `askDiscard`; `App`'s `dirty` and `pending` (Task 6 kept these names); `ProjectPage`'s start form, which is OpenProject's verbatim (Task 6); `getAgents()` and `AgentInfo` (`{name, label, available, reason}`).
- Produces: no new interfaces.

- [ ] **Step 1: Write the failing tests**

`web/src/editor/EditorView.test.tsx`, appended:
```tsx
test("discard bar closes when the edit is undone", async () => {
  mockFetch(base)
  await openAndEdit()
  fireEvent.click(screen.getByRole("button", { name: "Discard changes" }))
  expect(screen.getByText("Discard your changes?")).toBeTruthy()
  const original = fixtureJson.steps[0] as { prompt: string }
  fireEvent.change(screen.getByLabelText("Instructions"), { target: { value: original.prompt } })
  expect(screen.queryByText("Discard your changes?")).toBeNull()
})
```

`web/src/home/ProjectPage.test.tsx`. Copy `mockFetch` from `EditorView.test.tsx` into it.
```tsx
import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { ProjectPage } from "./ProjectPage"

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const project = { key: "k", path: "C:/code/demo", name: "demo", line_index: 0 }
const pipe = { file: ".claude/pipelines/p.yaml", name: "P", default: true, agent: "claude-code",
  steps: [{ id: "a", no: "01", name: "A", type: "agent", agent: "claude-code", parallel_group: null, on_send_back: null }] }

test("says Claude Code not found and blocks Start run", async () => {
  mockFetch({
    "GET /pipelines": { body: { pipelines: [pipe], errors: [] } },
    "GET /api/agents": { body: [{ name: "claude-code", label: "Claude Code", available: false, reason: "Claude Code not found at: claude" }] },
  })
  render(<ProjectPage projects={[project]} selected="k" tick={0} onSelect={() => {}} onOpened={() => {}} onStarted={() => {}} onEdit={() => {}} />)
  expect(await screen.findByText("Claude Code not found. Install Claude Code, then restart workbench.")).toBeTruthy()
  expect(screen.getByText("Claude Code not found at: claude")).toBeTruthy()
  expect((screen.getByRole("button", { name: "Start run" }) as HTMLButtonElement).disabled).toBe(true)
})
```
If Task 6 named `ProjectPage`'s props differently, use its names. The assertions stay as they are.

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: the two new tests FAIL.

- [ ] **Step 3: Implement**

`web/src/editor/EditorView.tsx`, after the `onDirtyChange` effect:
```tsx
  useEffect(() => { if (!dirty) setAskDiscard(false) }, [dirty]) // undoing the edits closes "Discard your changes?"
```

`web/src/App.tsx`, next to the other effects:
```tsx
  useEffect(() => { if (!dirty) setPending(null) }, [dirty]) // the same for the leave-the-editor bar
```

`web/src/home/ProjectPage.tsx`: import `getAgents` from `../api` and `type AgentInfo` from `../editor/Inspector`. Add, next to the other state:
```tsx
  const [agents, setAgents] = useState<AgentInfo[]>([])
  useEffect(() => { getAgents().then(setAgents, () => {}) }, [])
  const chosen = pipes.find(p => p.file === file)
  const used = new Set((chosen?.steps as { agent: string | null }[] | undefined ?? []).map(s => s.agent))
  const missing = agents.filter(a => !a.available && used.has(a.name))
```
Inside the start form, directly above `<div className="startrow">`:
```tsx
            {missing.map(a => (
              <p key={a.name} className="err" role="alert">
                {a.name === "claude-code" ? "Claude Code not found. Install Claude Code, then restart workbench." : `${a.label} is not set up yet.`}
                {a.reason && <> <small className="mono">{a.reason}</small></>}
              </p>
            ))}
```
On the Start run button, change `disabled={busy || !file || !title.trim()}` to `disabled={busy || !file || !title.trim() || missing.length > 0}`.

- [ ] **Step 4: Run** `npm --prefix web test` and `npx --prefix web tsc --noEmit -p web`. Expected: PASS.
- [ ] **Step 5: Commit** `fix(web): close discard bars on undo, say Claude Code not found before a run`

---

### Task 10: Phone width and the end-to-end check [tier: sonnet]

**Files:**
- Modify: `web/src/shell/shell.css`, `web/src/home/home.css`, `web/src/history/history.css`, `web/src/run/run.css`, `web/src/lineMap/lineMap.css`, `web/src/styles/tokens.css`

**Interfaces:**
- Consumes: every screen from Tasks 5–8.
- Produces: CSS only. There are no new components.
- Rules, at a container width of 480px or less (`@container`, the `.wb` container):
  - **Sidebar.** It becomes a top bar 56px high (`.app` is one column with rows `auto 1fr`): brand mark, All lines, line bullets and project nav icons in one row that scrolls sideways. The search and the group labels are hidden. The foot shows its dot only, and the mute button keeps a 40px target.
  - **Main.** Padding 12px, gap 10px. Header actions sit under the title, and buttons keep 34px and wrap.
  - **Home.** `.lrow` is one column and `.go` is hidden.
  - **History.** The Progress and Started columns are hidden. The started time shows under the run title (add `.r small.when`, which shows only at this width). The audit panel stacks under the table.
  - **Run view.** Your turn sits above the transcript (as at 1180px), the composer is full width, and the step panel is full width.
  - **Toast.** `left: 12px; right: 12px; width: auto`.
- `tokens.css`: `::-webkit-scrollbar-button { display: none; }` on inner scrollers (The Themed Scrollers Rule).

- [ ] **Step 1: Run** `npm --prefix web test`, `tsc`, `npm --prefix web run build` and `uv run pytest -q`. Expected: all green before any CSS changes.
- [ ] **Step 2: Implement** the rules above.
- [ ] **Step 3: Check it by eye** in the desktop app's browser pane.
  1. Start the demo: `WORKBENCH_FAKE=1 uv run workbench tests/fixtures/demo-project --no-browser --port 4567`, with `npm --prefix web run dev`. Open a second folder too, so there are two lines.
  2. **Home (D14).** The rows match the prototype. The asking line is first with a red edge, the sidebar count is red, and "Create a pipeline" shows for a folder with no pipelines.
  3. **Alerts.** Leave the run view, and when a permission ask opens, check that the toast appears with "Review". Hide the tab with another tab, wait for an ask, and check the notification and the sound. Mute, then check it stays silent.
  4. **Run view.** Hover a station to see its card. Send back at the gate and check the loop turns orange and flows backwards, then goes grey when the target finishes. Open a finished step and press Replay.
  5. **History (D15).** Fail a check (edit the demo's check command to `exit 1`), then Stop. History shows "Failed at <no>". Restart the server, press "Resume from <no> <name>", and check the run continues from that station. On a finished run, check "Run again", then set Transcripts kept to 7 days.
  6. **Reconnecting.** Stop the server: within a few seconds the sidebar says "Reconnecting…". Start it again: the indicator clears and the counts are right.
  7. **Phone.** `resize_window` to 390 × 844, in light and in dark. Check that `document.scrollingElement.scrollWidth <= 390`, that the map scrolls inside its card, and that no header text is clipped. Check home, history, the run view and the toast. Also check 761px and 1180px for regressions, then reset to desktop.

  Restore the demo fixture with `git checkout -- tests/fixtures/demo-project`, and stop every server you started.
- [ ] **Step 4: Run** the Step 1 commands again. Expected: green.
- [ ] **Step 5: Commit** `feat(web): phone width layout and themed scroller buttons`

---

## Later plans (unchanged)

- Plan 4: agents and settings. This covers the project agent picker, the Codex and Copilot providers, and linked folders with their editor control (D12, D13). The project settings screen lands there.
- Packaging: the single `.exe`.
