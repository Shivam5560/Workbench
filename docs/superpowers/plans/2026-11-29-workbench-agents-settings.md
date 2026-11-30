# Workbench Agents, Settings and Linked Folders Implementation Plan (Plan 4)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Review:** one whole-branch review at the end (Task 11), on the most capable model. There are no per-task reviews (user rule). Each task still ends green and committed.
>
> **Tiers:** every task heading carries an implementer tier. `haiku` tasks give the complete code: copy it, run the tests. `sonnet` tasks need judgment inside the interfaces given. `opus` is the final review.
>
> **Branch:** before Task 1, from an up-to-date `main`: `git checkout -b feat/agents-settings`. Never `git add -A`: `Workbench.zip` sits untracked in the repo root and must stay out of every commit. Add the paths each task names.

## Decisions for the user

The plan is written for the recommended option (first) in each row. Changing one changes the tasks named.

| # | Decision | Recommended (planned) | Alternative | Tasks |
|---|---|---|---|---|
| 1 | **Codex and Copilot can't stop mid-step to ask** (neither CLI's non-interactive mode has a permission callback), so Q3's "no tool runs unseen" can't hold for them. | Run them fenced, with no cards: Codex in `--sandbox workspace-write` (it changes only the step's folder and folders set to read and write, with no network, and runs commands unasked inside the sandbox). Copilot with `--allow-tool=read,write`: file tools only, so shell commands and URLs are denied. The settings screen says this in one line. | (b) Copilot gets `--allow-all-tools`, so it can run any command unseen. (c) A later plan drives both over ACP (`copilot --acp`, Zed's `codex-acp`) or `codex app-server`, which have real permission requests that could show the Your turn card. That is more work and less documented. | 4, 5, 8 |
| 2 | **Where a folder's "Always allow" is saved** (D13 says "saved locally"). | Workbench's own settings in app home (`~/.workbench`, the `settings` table), per project. Nothing is written into the repo, and the same entry serves all three agents. | Also write Claude Code's `permissions.additionalDirectories` into `.claude/settings.local.json`, so plain `claude` sessions see the folder too. That setting has no read-only mode, though, and Codex and Copilot still need Workbench's copy. | 1, 2 |
| 3 | **What the project's default agent controls.** | It seeds new pipelines (their `agent:` and so their folder) and the agent shown on home and in the sidebar foot. An existing pipeline file keeps its own `agent:` (pipelines are data the team owns), and steps still override per step. | At run time the project default replaces the pipeline file's `agent:` for steps without an override. A teammate's pipeline would then run on a different agent on each machine. | 6, 9 |
| 4 | **How long "Allow once" on a linked-folder card lasts.** | For the rest of that step: an agent reads many files, and asking per file would bury the person in cards. Writing into a folder that was only allowed for reading asks again. | One tool call only. | 3 |

Smaller calls this plan makes without asking:
- A step reaches only the linked folders it names in `linked_folders:` (by folder name, as the prototype's YAML `linked_folders: [broker-frontend]` does). The editor's "May use linked folders" checkbox fills that list.
- A name the project hasn't linked is skipped. The step still runs and its transcript says so.
- Suggestions come from `CLAUDE.md`, `.claude/CLAUDE.md` and `AGENTS.md`. Only folders that exist outside the project are suggested.

---

**Goal:** Each project picks its default agent (Claude Code, Codex or GitHub Copilot) on a Project settings screen, with an installed check. Any agent step can override it, and the Codex and Copilot steps really run. Projects list linked folders, suggested from CLAUDE.md or added by hand, each with an access level. The first time a Claude Code step reaches into a folder set to "ask", the run shows a Your turn card (allow once, always allow, don't allow), and "always" is saved on this machine (D12, D13).

**Architecture:**
- `linked.py` owns linked folders: suggestions, the saved list in the app-home settings table, access levels, and "which folder does this path fall in".
- The engine resolves a step's folders and passes them to the provider in `StepRequest.folders`. A provider raises a `FolderAsk` through the same `ask` callback as tool permissions, and the engine turns it into a `folder` ask: the Your turn card, the audit line and the alert.
- **Claude Code** gets folders allowed in settings as `add_dirs` (`--add-dir`). A PreToolUse hook enforces never and read-only and sends "ask" folders to `can_use_tool`, which shows the card. An allowed folder is added to the session with `PermissionUpdate(type="addDirectories")`.
- **Codex** and **Copilot** share a small subprocess provider (`providers/cli.py`) that streams their JSONL into `AgentEvent`s:
  - each gets only the folders the project always allows;
  - the prompt goes on stdin (Codex) or into a prompt file (Copilot), never on a command line;
  - steering is refused in plain words, follow-ups resume the session, and Stop kills the process tree.
- The project's default agent is a setting in app home.

**Tech Stack:** no new dependencies. Backend: FastAPI, LangGraph, claude-agent-sdk 0.2.189 and asyncio subprocesses. Frontend: React 18 and Vitest.

**Spec:**
- `docs/spec/2026-11-26-pipeline-workbench-design.md`: D7 (storage per agent folder), D12, D13, D16 (linked folders resolved from the main folder), D17 (app home), Q3, §5 Security.
- `docs/spec/DESIGN.md`: tokens, The Your Turn Rule, The Tabular Rule, mono only for paths and commands.
- `docs/spec/PRODUCT.md`.
- `docs/spec/design/line-map.html`, these parts:
  - the `data-v="st"` markup;
  - `renderSettings()` and the `AG` table;
  - the `ask.type==='folder'` Your turn card;
  - `folderAsk()`;
  - the `.stbody .scard .agents .agent .links .link .add` CSS.
- Earlier plans for what exists: `docs/superpowers/plans/2026-11-26-workbench-walking-skeleton.md`, `2026-11-27-workbench-pipeline-editor.md`, `2026-11-27-workbench-home-history-polish.md`.

**Research (2026-11-29). What the CLI providers assume:**
- **Codex** ([non-interactive docs](https://learn.chatgpt.com/docs/non-interactive-mode)).
  - `codex exec --json` writes JSONL to stdout. The events are `thread.started{thread_id}`, `turn.started`, `turn.completed{usage{input_tokens, cached_input_tokens, output_tokens}}`, `turn.failed`, `item.*` and `error`.
  - Item types: agent messages, reasoning, command executions, file changes, MCP tool calls, web searches and plan updates.
  - `-` reads the prompt from stdin.
  - The default sandbox is read-only. `--sandbox workspace-write` allows edits.
  - `--skip-git-repo-check` runs outside git.
  - `codex exec [opts] resume <id>` continues a session. `-C`, `--sandbox` and `--add-dir` go before `resume`.
  - Exec mode has no approval round-trip.
  - Assumed, not documented: item field names `text`, `command`, `exit_code`, `changes[{path, kind}]`, `server`, `tool` and `query` (from the open-source exec event types), and that `--add-dir` works for a fresh run as it does for resume.
- **GitHub Copilot CLI** ([programmatic reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference)).
  - Flags:
    - `-p PROMPT` runs one prompt and exits;
    - `--output-format=json` writes JSONL, whose event schema is not published;
    - `--allow-tool` / `--deny-tool` take `shell(...)`, `write`, `read`, `url` and MCP names;
    - `--add-dir` (repeatable) adds to the allowed paths;
    - `--no-ask-user`.
  - Tools that need approval are denied in `-p` mode when nothing allows them.
  - The run ends with a `copilot --resume=SESSION-ID` hint.
  - Assumed, not documented: `-p` works together with `--resume=<id>`, and event names look like `assistant.message`, `assistant.reasoning`, `tool.execution_start`, `*.error` and `sessionId`. The parser matches on type-name patterns and skips anything else.
- **Both:**
  - Installed check: `shutil.which(...)`, plus "Found on this machine" or "Not found on PATH". Logging in is the CLI's own business: Workbench never reads or passes tokens or keys.
  - On Windows both are often npm `.cmd` shims, and cmd.exe would read `"`, `&` and `%` in a prompt as syntax. So no prompt is ever passed as a command-line argument.
- **Claude SDK 0.2.189** (read from `site-packages/claude_agent_sdk/types.py`, 2026-11-29):
  - `ToolPermissionContext.blocked_path` names the path outside the allowed directories.
  - A PreToolUse hook's `permissionDecision: "ask"` reaches `can_use_tool`, with its reason forwarded.
  - `PermissionResultAllow(updated_permissions=[PermissionUpdate(type="addDirectories", directories=[...], destination="session")])` adds a working directory for the rest of the session.

## Global Constraints

- Every Global Constraint of Plans 1, 2 and 3 still holds.
- **Nothing new is written into a project.** Linked folders, their access levels and the project's default agent live in the app-home `settings` table, under the keys `linked:<project_key>` and `agent:<project_key>`. The only project write stays Plan 1's `.claude/settings.local.json` for a tool "Always allow".
- **No credentials.**
  - No provider reads, stores or passes a token, key or login. Each CLI uses its own login.
  - Tests never start a real `claude`, `codex` or `copilot`: they use Python stubs. Live tests stay behind `WORKBENCH_LIVE=1`.
- **No prompt on a command line** for Codex or Copilot (Codex: stdin; Copilot: a prompt file under `<app home>/prompts/`, deleted when the call ends).
- **The Your Turn Rule.**
  - The folder card is a Your turn card: red station, pill, toast.
  - "Not found on PATH" and refusals ("…is off limits…", "…is read only…") are never red.
- **Copy.** These strings come from the prototype or are set by this plan, and are final:
  - Settings: "Project settings", "Agent", "Linked folders", "Found on this machine", "Not found on PATH", "Add a folder…".
  - Access levels: "Ask each time", "Always allow, read only", "Always allow, read and write", "Never allow".
  - Folder card: "Wants to read another repo", "Wants to change files in another repo", "Read only: nothing in that repo will be changed.", "Allow once", "Always allow", "Don't allow", `"Always allow" saves it in project settings, under Linked folders.`
  - Alerts and status: "Wants to read a linked folder", "an agent wants to read a linked folder".
  - Refusals: "<shown> is off limits for this project.", "<shown> is read only for this project.", "The person running this pipeline did not allow <shown>.", "<Label> can't take messages during a step. Ask it a follow-up when the step finishes.", "<exe> was not found on PATH".
  - Notes: "Linked folder <name> is not set up in project settings, so this step runs without it."
  - Errors: "Folder not found: <raw>", "That folder is inside this project, so its agents can already reach it."
- **Numbers.**
  - Codex and Copilot report cost 0 USD, so the run budget only counts Claude Code. Codex tokens are `input_tokens + output_tokens`.
  - A CLI step's error is the last non-empty stderr line, up to 500 characters.
  - The JSONL line limit is 16 MiB.
- **DESIGN.md:**
  - tabular figures;
  - mono only for paths and commands (linked folder paths are mono);
  - one easing, `var(--ease)`;
  - agent cards 14px radius, settings cards 18px.
- **Out of scope:**
  - the prototype's "When a run needs you" settings card (mute already lives in the sidebar foot);
  - removing a linked folder ("Never allow" covers it);
  - Codex and Copilot permission cards (Decision 1c);
  - the single `.exe`.

## Review Focus

1. **Codex or Copilot isn't installed (or not logged in).** The settings card says "Not found on PATH". The project page blocks Start run, and the API refuses with "Codex not found: codex was not found on PATH". A CLI that starts but fails ends the step with its last stderr line, and the run never hangs. *(Task 4: `test_missing_cli_fails_the_step_without_spawning`, `test_cli_failure_reports_stderr_tail`. Task 6: `test_agents_report_missing_cli_and_start_is_refused`)*
2. **An agent goes for a folder set to "Never allow", or writes into one set to read only, including through a Bash command or a path Claude Code reports as `blocked_path`.** File tools are denied without a card, and a Bash command into a read-only folder still gets the ordinary command card. *(Task 3: `test_folder_hook_by_access_level`, `test_blocked_path_from_the_cli_counts`, `test_folder_denied_and_bash_still_gets_command_card`)*
3. **"Always allow" on the folder card.** The next step and the next run don't ask again, settings shows "Always allow, read only", and nothing appears in the project. *(Task 2: `test_folder_always_saves_access_for_later_steps`)*
4. **Stop during a Codex or Copilot step, or a CLI that floods or prints junk.** Stop kills the CLI's whole process tree. Lines that aren't JSON are skipped, and lines up to 16 MiB don't break the reader. *(Task 4: `test_cancel_kills_the_cli`, `test_cli_failure_reports_stderr_tail`)*
5. **CLAUDE.md names paths that don't exist, paths inside the project, or URLs, or someone types such a path by hand.** None of them is suggested. A typed one is refused with a plain sentence, and a pipeline naming a folder this machine hasn't linked still runs, with a note. *(Task 1: `test_suggest_from_claude_md`, `test_check_folder_refuses`. Task 2: `test_step_gets_only_its_named_linked_folders`)*

---

## File Structure

```
src/workbench/
  linked.py            # NEW: LinkedFolder, suggest, saved/linked_folders, check_folder, set_access, step_folders, folder_of
  procs.py             # NEW: kill_tree (moved from engine/steps.py, shared with the CLI providers)
  providers/base.py    # + FolderAsk; StepRequest.add_dirs -> folders: list[LinkedFolder]; Ask takes either ask
  providers/fake.py    # scripts may contain FolderAsk
  providers/demo.py    # Implement step asks for ../broker-frontend
  providers/claude.py  # FolderGuard: hook + can_use_tool for linked folders; add_dirs from settings
  providers/cli.py     # NEW: CliProvider (subprocess + JSONL), Acc, tool()
  providers/codex.py   # NEW: CodexProvider, parse_codex
  providers/copilot.py # NEW: CopilotProvider, parse_copilot
  engine/asks.py       # + "folder" kind, LIVE_KINDS
  engine/steps.py      # step folders from linked.py, folder asks, "always" -> set_access
  engine/runner.py     # folder asks are live asks (not interrupts)
  audit.py             # folder ask/answer lines
  api.py               # project settings, agent, linked folder routes; home lines carry agent
  cli.py               # real providers for all three agents
tests/
  test_linked.py, test_codex.py, test_copilot.py, test_settings_api.py   # NEW
  test_runner.py, test_audit.py, test_claude_adapter.py, test_claude_live.py, test_cli.py  # extended
web/src/
  api.ts                     # + settings types and calls; HomeJson line.agent
  run/reducer.ts             # + "folder" AskKind and answer words
  run/YourTurn.tsx           # + Folder card
  run/Composer.tsx           # only Claude Code steps take messages
  run/RunView.tsx, home/status.ts, shell/alerts.ts   # folder copy
  run/run.css                # .cmd code small
  settings/SettingsView.tsx  # NEW: agent cards + linked folders (D12, D13)
  settings/settings.css      # NEW
  App.tsx                    # "st" page
  shell/Shell.tsx            # ShellFoot shows the project's agent
  home/HomeView.tsx          # tag shows the project's agent
  home/ProjectPage.tsx       # "<Agent> not found" copy
  editor/model.ts            # blankModel(agent)
  editor/EditorView.tsx      # defaultAgent; linked folder names to Inspector
  editor/Inspector.tsx       # "May use linked folders"; "(not installed)"
README.md                    # Agents and linked folders section
```

Test commands used throughout:
- `uv run pytest -q` (all) or `uv run pytest tests/<file>.py -q`;
- `npm --prefix web test`;
- `npx --prefix web tsc --noEmit -p web`.

---

### Task 1: Linked folders core [tier: haiku]

**Files:**
- Create: `src/workbench/linked.py`
- Test: `tests/test_linked.py`

**Interfaces:**
- Consumes: `Store.get_setting/set_setting` (store.py) and `project_key` (paths.py).
- Produces, in `workbench.linked`:
  - `Access = Literal["ask", "read", "rw", "never"]` and `ACCESS`.
  - `LinkedFolder(path: Path, shown: str, access: Access, source: str, quote: str | None = None)`: frozen, with a `.name` property.
  - `suggest(project) -> list[LinkedFolder]`.
  - `saved(store, project) -> list[LinkedFolder]`.
  - `linked_folders(store, project) -> list[LinkedFolder]`: saved folders first, then unsaved suggestions, which ask each time.
  - `check_folder(project, raw: str) -> Path`: raises `ValueError` with the copy above.
  - `set_access(store, project, path, access) -> LinkedFolder`.
  - `step_folders(folders, wanted: list[str]) -> tuple[list[LinkedFolder], list[str]]`.
  - `folder_of(target: str, cwd: Path, folders) -> LinkedFolder | None`.

- [ ] **Step 1: Write the failing tests** in `tests/test_linked.py`

```python
import re

import pytest

from workbench.linked import (LinkedFolder, check_folder, folder_of, linked_folders, saved, set_access,
                              step_folders, suggest)
from workbench.store import Store


@pytest.fixture
def tree(tmp_path):
    proj = tmp_path / "broker"
    proj.mkdir()
    (tmp_path / "broker-frontend").mkdir()
    (tmp_path / "contracts").mkdir()
    (proj / "src").mkdir()
    (proj / "CLAUDE.md").write_text(
        "# Notes\nThe frontend lives in ../broker-frontend.\nSee `../missing-repo` and src/ and /api/runs.\n"
        "Docs: https://example.com/a/b\n", encoding="utf-8")
    return proj.resolve()


def test_suggest_from_claude_md(tree):
    [f] = suggest(tree)
    assert f.path == (tree.parent / "broker-frontend").resolve()
    assert (f.shown, f.access, f.source, f.name) == ("../broker-frontend", "ask", "From CLAUDE.md, line 2", "broker-frontend")
    assert f.quote == "The frontend lives in ../broker-frontend."


def test_saved_folder_wins_over_suggestion_and_keeps_its_source(tree, tmp_path):
    store = Store(tmp_path / "home")
    fe = tree.parent / "broker-frontend"
    f = set_access(store, tree, fe, "read")
    assert (f.access, f.source) == ("read", "From CLAUDE.md, line 2")
    set_access(store, tree, tree.parent / "contracts", "never")
    got = linked_folders(store, tree)
    assert [(x.shown, x.access, x.source) for x in got] == [
        ("../broker-frontend", "read", "From CLAUDE.md, line 2"), ("../contracts", "never", "Added by you")]
    set_access(store, tree, fe, "rw")
    assert [x.access for x in saved(store, tree)] == ["rw", "never"]


def test_set_access_rejects_unknown_level(tree, tmp_path):
    with pytest.raises(ValueError):
        set_access(Store(tmp_path / "home"), tree, tree.parent / "contracts", "maybe")


@pytest.mark.parametrize("raw,msg", [
    ("../nope", "Folder not found: ../nope"), ("  ", "Folder not found:   "),
    ("src", "That folder is inside this project, so its agents can already reach it."),
    (".", "That folder is inside this project, so its agents can already reach it.")])
def test_check_folder_refuses(tree, raw, msg):
    with pytest.raises(ValueError, match=re.escape(msg)):
        check_folder(tree, raw)


def test_check_folder_accepts_sibling_and_absolute(tree):
    c = (tree.parent / "contracts").resolve()
    assert check_folder(tree, "../contracts") == c == check_folder(tree, str(c))


def test_step_folders_by_name_or_shown(tree):
    a = LinkedFolder(tree.parent / "broker-frontend", "../broker-frontend", "ask", "x")
    b = LinkedFolder(tree.parent / "contracts", "../contracts", "read", "x")
    assert step_folders([a, b], ["broker-frontend", "../contracts", "nope", "contracts"]) == ([a, b], ["nope"])
    assert step_folders([a, b], []) == ([], [])


def test_folder_of_paths_and_globs(tree):
    fe = (tree.parent / "broker-frontend").resolve()
    a = LinkedFolder(fe, "../broker-frontend", "ask", "x")
    assert folder_of("../broker-frontend/src/App.tsx", tree, [a]) == a
    assert folder_of(str(fe / "x"), tree, [a]) == a
    assert folder_of("../broker-frontend/**/*.ts", tree, [a]) == a
    assert folder_of("src/app.py", tree, [a]) is None
    assert folder_of("-la", tree, [a]) is None
    assert folder_of("../broker-frontend-old/x", tree, [a]) is None
    assert folder_of("anything", tree, []) is None
```

- [ ] **Step 2: Run** `uv run pytest tests/test_linked.py -q`. Expected: FAIL with `ModuleNotFoundError: No module named 'workbench.linked'`.

- [ ] **Step 3: Implement** `src/workbench/linked.py`

```python
"""Linked folders (D13): other repos a project's agents may reach, each with an access level.

Saved on this machine in the app-home settings table (never in the project), under linked:<project_key>."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from workbench.paths import project_key
from workbench.store import Store

Access = Literal["ask", "read", "rw", "never"]
ACCESS: tuple[str, ...] = ("ask", "read", "rw", "never")
NOTES = ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md")
# ../x, ..\x, ~/x, C:\x, /x: a path-looking word not glued to a word, dot, colon or slash before it (so no URLs)
_PATH = re.compile(r"(?<![\w.~:/\\-])((?:\.\.|~|[A-Za-z]:)?(?:[\\/][\w.\-]+)+)")


@dataclass(frozen=True)
class LinkedFolder:
    path: Path                # absolute, resolved
    shown: str                # "../name" for a sibling of the project, else the absolute path
    access: Access
    source: str               # "From CLAUDE.md, line 14" or "Added by you"
    quote: str | None = None  # the line that names it

    @property
    def name(self) -> str:
        return self.path.name


def _key(project: Path) -> str:
    return f"linked:{project_key(project)}"


def shown(project: Path, path: Path) -> str:
    return f"../{path.name}" if path.parent == Path(project).resolve().parent else str(path)


def _outside(project: Path, p: Path) -> bool:
    return p != project and not p.is_relative_to(project)


def _dir(project: Path, raw: str) -> Path | None:
    try:
        p = (project / Path(raw).expanduser()).resolve()
        return p if p.is_dir() else None
    except (OSError, RuntimeError, ValueError):
        return None


def suggest(project: Path) -> list[LinkedFolder]:
    """Folders outside the project, named in its CLAUDE.md or AGENTS.md, that exist on this machine."""
    project = Path(project).resolve()
    out: dict[Path, LinkedFolder] = {}
    for note in NOTES:
        f = project / note
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines() if f.is_file() else []
        except OSError:
            continue
        for n, line in enumerate(lines, 1):
            for m in _PATH.finditer(line):
                p = _dir(project, m.group(1).rstrip("."))
                if p is not None and p not in out and _outside(project, p):
                    out[p] = LinkedFolder(p, shown(project, p), "ask", f"From {note}, line {n}", line.strip()[:120])
    return list(out.values())


def saved(store: Store, project: Path) -> list[LinkedFolder]:
    project = Path(project).resolve()
    return [LinkedFolder(Path(r["path"]), shown(project, Path(r["path"])), r["access"], r["source"], r.get("quote"))
            for r in store.get_setting(_key(project), [])]


def linked_folders(store: Store, project: Path) -> list[LinkedFolder]:
    """Saved folders, then suggestions not saved yet (those ask each time)."""
    have = saved(store, project)
    known = {f.path for f in have}
    return have + [f for f in suggest(project) if f.path not in known]


def check_folder(project: Path, raw: str) -> Path:
    """A folder typed by hand, relative to the project or absolute. ValueError says what is wrong."""
    project = Path(project).resolve()
    p = _dir(project, raw.strip()) if raw.strip() else None
    if p is None:
        raise ValueError(f"Folder not found: {raw}")
    if not _outside(project, p):
        raise ValueError("That folder is inside this project, so its agents can already reach it.")
    return p


def set_access(store: Store, project: Path, path: Path, access: str) -> LinkedFolder:
    if access not in ACCESS:
        raise ValueError(f"access must be one of {ACCESS}, got {access!r}")
    project, path = Path(project).resolve(), Path(path).resolve()
    rows: list[dict] = store.get_setting(_key(project), [])
    row = next((r for r in rows if Path(r["path"]) == path), None)
    if row is None:
        hint = next((f for f in suggest(project) if f.path == path), None)
        row = {"path": str(path), "source": hint.source if hint else "Added by you", "quote": hint.quote if hint else None}
        rows.append(row)
    row["access"] = access
    store.set_setting(_key(project), rows)
    return LinkedFolder(path, shown(project, path), access, row["source"], row["quote"])  # type: ignore[arg-type]


def step_folders(folders: list[LinkedFolder], wanted: list[str]) -> tuple[list[LinkedFolder], list[str]]:
    """The project folders a step names in linked_folders (by folder name, as shown, or by path), and names not found."""
    hits: list[LinkedFolder] = []
    missing: list[str] = []
    for w in wanted:
        f = next((f for f in folders if w in (f.name, f.shown, str(f.path))), None)
        if f is None:
            missing.append(w)
        elif f not in hits:
            hits.append(f)
    return hits, missing


def folder_of(target: str, cwd: Path, folders: list[LinkedFolder]) -> LinkedFolder | None:
    """The linked folder a tool's path argument points into (a glob by its fixed prefix), if any."""
    t = re.split(r"[*?\[{]", target, maxsplit=1)[0].strip()
    if not t or not folders:
        return None
    try:
        p = (Path(cwd) / Path(t).expanduser()).resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    return next((f for f in folders if p == f.path or p.is_relative_to(f.path)), None)
```

- [ ] **Step 4: Run** `uv run pytest tests/test_linked.py -q`. Expected: PASS.
- [ ] **Step 5: Commit**

```bash
git add src/workbench/linked.py tests/test_linked.py
git commit -m "feat: linked folders: suggestions from CLAUDE.md, access levels saved on this machine"
```

---

### Task 2: Provider contract and engine: folder asks [tier: haiku]

**Files:**
- Create: `src/workbench/procs.py`
- Modify:
  - `src/workbench/providers/base.py`, `src/workbench/providers/fake.py`, `src/workbench/providers/demo.py`;
  - `src/workbench/engine/asks.py`, `src/workbench/engine/steps.py`, `src/workbench/engine/runner.py`;
  - `src/workbench/audit.py`.
- Test: `tests/test_runner.py`, `tests/test_audit.py`

**Interfaces:**
- Consumes: Task 1's `LinkedFolder`, `linked_folders`, `step_folders` and `set_access`.
- Produces:
  - `providers.base.FolderAsk(step_id: str, folder: LinkedFolder, write: bool, tool: str)`.
  - `StepRequest(run_id, step_id, prompt, cwd, folders: list[LinkedFolder], resume_session, budget_usd)`. `folders` takes the position `add_dirs` had, so positional `[]` callers keep working.
  - `Ask = Callable[[PermissionAsk | FolderAsk], Awaitable[Decision]]`.
  - `engine.asks.LIVE_KINDS = ("permission", "folder")`, and `DECISIONS["folder"] == ("allow_once", "always", "deny")`.
  - Ask events of kind `folder` carry the payload `{path: shown, name, write, tool, source, quote}`.
  - `procs.kill_tree(proc) -> None`.

- [ ] **Step 1: Write the failing tests**

`tests/test_runner.py`: add these imports at the top:
```python
from workbench.linked import LinkedFolder, linked_folders, set_access
from workbench.providers.base import FolderAsk
```
and append:
```python
def sibling(project, name="fe"):
    d = project.parent / name
    d.mkdir(exist_ok=True)
    return d.resolve()


async def test_step_gets_only_its_named_linked_folders(runner, project, fake):
    fe, other = sibling(project, "fe"), sibling(project, "other")
    set_access(runner.store, project, fe, "read")
    set_access(runner.store, project, other, "rw")
    write_pipeline(project, agent("a", linked_folders=["fe", "ghost"]), agent("b"))
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "done")
    a, b = fake.requests
    assert [(f.path, f.access) for f in a.folders] == [(fe, "read")] and b.folders == []
    notes = [e.data["text"] for e in runner.store.events(rid) if e.kind == "text"]
    assert notes == ["Linked folder ghost is not set up in project settings, so this step runs without it."]


async def test_folder_always_saves_access_for_later_steps(runner, project, fake):
    fe = sibling(project)
    set_access(runner.store, project, fe, "ask")
    write_pipeline(project, agent("a", linked_folders=["fe"]), agent("b", linked_folders=["fe"]))
    fake.script = {"a": [FolderAsk("a", LinkedFolder(fe, "../fe", "ask", "Added by you"), False, "Read")]}
    rid = await runner.start(project, PIPE, "t", None)
    ask = await until(lambda: ask_of(runner, rid, "folder"))
    assert ask["payload"] == {"path": "../fe", "name": "fe", "write": False, "tool": "Read",
                              "source": "Added by you", "quote": None}
    assert status(runner, rid) == "waiting"
    await runner.answer(rid, ask["ask_id"], "always")
    await until(lambda: status(runner, rid) == "done")
    assert [x.access for x in linked_folders(runner.store, project)] == ["read"]
    assert fake.requests[1].folders[0].access == "read"
    assert not (project / ".claude" / "settings.local.json").exists()  # nothing written into the project


async def test_message_during_folder_ask_expires_it(runner, project, fake):
    fe = sibling(project)
    set_access(runner.store, project, fe, "ask")
    write_pipeline(project, agent("a", linked_folders=["fe"]), GATE)
    fake.script = {"a": [FolderAsk("a", LinkedFolder(fe, "../fe", "ask", "Added by you"), False, "Read")]}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: ask_of(runner, rid, "folder"))
    await runner.message(rid, "a", "skip the frontend")
    await until(lambda: ask_of(runner, rid, "gate"))
    assert ask_of(runner, rid, "folder") is None
```

`tests/test_audit.py`, appended:
```python
def test_folder_lines():
    p = {"path": "../fe", "name": "fe", "write": False, "tool": "Read", "source": "Added by you", "quote": None}
    got = lines(("ask", "a", {"ask_id": "1", "kind": "folder", "payload": p}),
                ("answer", "a", {"ask_id": "1", "decision": "always", "note": None}, "you"),
                ("ask", "b", {"ask_id": "2", "kind": "folder", "payload": {**p, "write": True}}),
                ("answer", "b", {"ask_id": "2", "decision": "deny", "note": None}, "you"))
    assert [x["text"] for x in got] == ["01 A asked to read ../fe", "Always allow ../fe, read only (01 A)",
                                        "03 B asked to change files in ../fe", "Didn't allow ../fe (03 B)"]
```

- [ ] **Step 2: Run** `uv run pytest tests/test_runner.py tests/test_audit.py -q`. Expected: FAIL (`ImportError: cannot import name 'FolderAsk'`).

- [ ] **Step 3: Implement**

`src/workbench/procs.py` (new). Move `_kill_tree` here from `engine/steps.py`, renamed:
```python
"""Ending a child process together with everything it started."""
import os
import signal
import subprocess


def kill_tree(proc) -> None:
    """The process and everything it started (proc.kill() would leave the children running)."""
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

`src/workbench/engine/steps.py`:
- Delete `_kill_tree` and the `import signal` and `import subprocess` lines. Keep `import os`.
- Add `from workbench.procs import kill_tree` and replace the one call `_kill_tree(proc)` with `kill_tree(proc)`.
- Change the imports to:
```python
from workbench.linked import linked_folders, set_access, step_folders
from workbench.providers.base import Decision, FolderAsk, PermissionAsk, StepRequest
```
- In `Steps.agent`, replace the `req = StepRequest(...)` statement with:
```python
        folders, missing = step_folders(linked_folders(R.store, run.project), step.linked_folders)  # D16: main folder
        for name in missing:  # a teammate's pipeline may name a folder this machine has not linked
            R._emit(run.id, "text", step.id,
                    {"text": f"Linked folder {name} is not set up in project settings, so this step runs without it."})
        req = StepRequest(run.id, step.id, prompt, run.cwd, folders,
                          run.resume.pop(step.id, None), row.budget_usd - row.cost_usd)
```
- Replace `_asker` with:
```python
    def _asker(self, run, step_id: str):
        R = self.runner

        async def ask(pa: PermissionAsk | FolderAsk) -> Decision:
            if isinstance(pa, FolderAsk):
                f = pa.folder
                kind, payload = "folder", {"path": f.shown, "name": f.name, "write": pa.write, "tool": pa.tool,
                                           "source": f.source, "quote": f.quote}
            else:
                kind, payload = "permission", {"tool": pa.tool, "input": pa.input, "rule": pa.rule}
            ask_id, fut = R._open_ask(run, kind, step_id, payload)
            R._step(run, step_id, "ask")
            R._refresh(run)
            try:
                decision, _ = await fut
            finally:  # cancelled (stop): the card must not stay open
                if R.asks.is_open(ask_id):
                    R._expire(run, ask_id)
            if decision == "always" and isinstance(pa, FolderAsk):
                set_access(R.store, run.project, pa.folder.path, "rw" if pa.write else "read")  # this machine only
            elif decision == "always":
                add_allow(run.project, pa.rule)  # the original project keeps the rule
                if run.cwd != run.project:  # a worktree slot: Claude runs there and reads its own settings
                    add_allow(run.cwd, pa.rule)
            R._step(run, step_id, "run")
            R._refresh(run)
            return decision

        return ask
```

`src/workbench/providers/base.py`:
- Add `from workbench.linked import LinkedFolder`.
- After `PermissionAsk`, add:
```python
@dataclass
class FolderAsk:
    """An agent reaches into a linked folder set to "ask", or wants to write where it was only allowed to read."""
    step_id: str
    folder: LinkedFolder
    write: bool
    tool: str
```
- In `StepRequest`, replace `add_dirs: list[Path]` with:
```python
    folders: list[LinkedFolder]  # the step's linked folders, each with its project access level (D13)
```
- Change `Ask` to `Ask = Callable[[PermissionAsk | FolderAsk], Awaitable[Decision]]`.
- In `Provider`, replace the `steer` line with:
```python
    async def steer(self, run_id: int, step_id: str, text: str) -> None: ...  # ValueError: this agent can't be steered
```

`src/workbench/providers/fake.py`: import `FolderAsk` and change `if isinstance(item, PermissionAsk):` to `if isinstance(item, (PermissionAsk, FolderAsk)):`.

`src/workbench/providers/demo.py`:
- Add the imports `from pathlib import Path` and `from workbench.linked import LinkedFolder`, and import `FolderAsk` from base.
- In `"implement"`, after `_tool("Read", "specs/fee-cap-before-fx/spec.md"),`, insert:
```python
        FolderAsk("implement", LinkedFolder(Path("../broker-frontend"), "../broker-frontend", "ask",
                                            "From CLAUDE.md, line 14", "The frontend lives in ../broker-frontend"),
                  False, "Read"),
        _tool("Read", "../broker-frontend/src/quote/FeeRow.tsx", "linked folder"),
```

`src/workbench/engine/asks.py`:
- `AskKind = Literal["permission", "folder", "gate", "check_failed", "budget"]`
- Add `"folder": ("allow_once", "always", "deny"),` to `DECISIONS`.
- Add `LIVE_KINDS = ("permission", "folder")  # asks a provider call waits on; not graph interrupts`.

`src/workbench/engine/runner.py`:
- Import `LIVE_KINDS` with `DECISIONS`.
- In `message`, change `if a["kind"] == "permission" and a["step_id"] == step_id:` to `if a["kind"] in LIVE_KINDS and a["step_id"] == step_id:`.
- In `_drive`, change `if a["kind"] != "permission" and (a["kind"], a["step_id"]) not in live:` to `if a["kind"] not in LIVE_KINDS and (a["kind"], a["step_id"]) not in live:`.

`src/workbench/audit.py`:
- In the `elif k == "ask":` branch, after the `permission` case, add:
```python
            elif d["kind"] == "folder":
                sys(e, f"{S(e.step_id)} asked to {'change files in' if p['write'] else 'read'} {p['path']}")
```
- In `_answer`, before `elif kind == "check_failed":`, add:
```python
    elif kind == "folder":
        level = "read and write" if p["write"] else "read only"
        text = {"allow_once": f"Allowed once: {p['path']} ({s})", "always": f"Always allow {p['path']}, {level} ({s})",
                "deny": f"Didn't allow {p['path']} ({s})"}[dec]
```

`src/workbench/providers/claude.py` (a stopgap that keeps the provider working until Task 3 replaces it): in `run_step`, change `req.add_dirs` to `[f.path for f in req.folders if f.access in ("read", "rw")]`.

- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all PASS.
- [ ] **Step 5: Commit**

```bash
git add src/workbench/procs.py src/workbench/providers/base.py src/workbench/providers/fake.py src/workbench/providers/demo.py src/workbench/engine/asks.py src/workbench/engine/steps.py src/workbench/engine/runner.py src/workbench/audit.py src/workbench/providers/claude.py tests/test_runner.py tests/test_audit.py
git commit -m "feat: folder asks: steps get their linked folders, always-allow saved on this machine"
```

---

### Task 3: Claude Code linked-folder guard [tier: sonnet]

The code is given in full. It is sonnet because the hook and `can_use_tool` interplay depends on SDK behaviour (see Research). If a test shows the SDK differs, keep the tests' intent and adapt the code.

**Files:**
- Modify: `src/workbench/providers/claude.py`
- Test: `tests/test_claude_adapter.py`, `tests/test_claude_live.py`

**Interfaces:**
- Consumes: Task 1's `LinkedFolder` and `folder_of`, and Task 2's `FolderAsk` and `StepRequest.folders`.
- Produces:
  - `FolderGuard(cwd, folders)` with `.add_dirs() -> list[Path]`, `.hit(tool, inp, blocked=None)`, `.refusal(f, tool) -> str | None`, `.must_ask(f, tool) -> bool`, `async .hook(inp, tool_use_id, ctx) -> dict`, and `.level: dict[Path, str]`.
  - `make_can_use_tool(step_id, ask, guard: FolderGuard | None = None)`. The two-argument calls in existing tests keep working.

- [ ] **Step 1: Write the failing tests**

`tests/test_claude_adapter.py`: add `from workbench.linked import LinkedFolder` and `from workbench.providers.base import FolderAsk, StepRequest` at the top, and append:
```python
def guard(tmp_path, access):
    from workbench.providers.claude import FolderGuard
    proj, fe = tmp_path / "p", tmp_path / "fe"
    proj.mkdir(exist_ok=True)
    fe.mkdir(exist_ok=True)
    return FolderGuard(proj, [LinkedFolder(fe.resolve(), "../fe", access, "Added by you")])


def decision(out):
    return out.get("hookSpecificOutput", {}).get("permissionDecision")


READ_FE = ("Read", {"file_path": "../fe/a.ts"})
EDIT_FE = ("Edit", {"file_path": "../fe/a.ts", "old_string": "a", "new_string": "b"})
BASH_FE = ("Bash", {"command": "ls ../fe"})


async def test_folder_hook_by_access_level(tmp_path):
    cases = {"never": ["deny", "deny", "deny"], "read": [None, "deny", "ask"],
             "rw": [None, None, None], "ask": ["ask", "ask", "ask"]}
    for access, want in cases.items():
        g = guard(tmp_path, access)
        for (tool, inp), d in zip([READ_FE, EDIT_FE, BASH_FE], want):
            assert decision(await g.hook(pre_tool(tool, inp), "t1", {"signal": None})) == d, (access, tool)
        assert await g.hook(pre_tool("Read", {"file_path": "src/a.py"}), "t1", {"signal": None}) == {}
    out = await guard(tmp_path, "read").hook(pre_tool(*EDIT_FE), "t1", {"signal": None})
    assert out["hookSpecificOutput"]["permissionDecisionReason"] == "../fe is read only for this project."


async def test_folder_ask_once_then_reads_pass_and_writes_ask_again(tmp_path):
    g, asked = guard(tmp_path, "ask"), []

    async def ask(a):
        asked.append(a)
        return "allow_once"

    cb = make_can_use_tool("impl", ask, g)
    r = await cb(*READ_FE, ctx())
    assert r.behavior == "allow" and r.updated_permissions[0].type == "addDirectories"
    assert r.updated_permissions[0].directories == [str((tmp_path / "fe").resolve())]
    [a] = asked
    assert isinstance(a, FolderAsk) and (a.step_id, a.folder.shown, a.write, a.tool) == ("impl", "../fe", False, "Read")
    assert decision(await g.hook(pre_tool("Read", {"file_path": "../fe/b.ts"}), "t1", {})) is None
    assert decision(await g.hook(pre_tool("Write", {"file_path": "../fe/b.ts", "content": "x"}), "t1", {})) == "ask"
    r = await cb("Write", {"file_path": "../fe/b.ts", "content": "x"}, ctx())
    assert r.behavior == "allow" and asked[-1].write is True and g.level[(tmp_path / "fe").resolve()] == "rw"


async def test_folder_denied_and_bash_still_gets_command_card(tmp_path):
    async def deny(a):
        return "deny"

    r = await make_can_use_tool("impl", deny, guard(tmp_path, "ask"))(*READ_FE, ctx())
    assert r.behavior == "deny" and r.message == "The person running this pipeline did not allow ../fe."
    asked = []

    async def allow(a):
        asked.append(a)
        return "allow_once"

    r = await make_can_use_tool("impl", allow, guard(tmp_path, "ask"))(*BASH_FE, ctx())
    assert r.behavior == "allow" and [type(a).__name__ for a in asked] == ["FolderAsk", "PermissionAsk"]


async def test_blocked_path_from_the_cli_counts(tmp_path):
    g = guard(tmp_path, "never")
    r = await make_can_use_tool("impl", None, g)(
        "Bash", {"command": "cat x"}, NS(signal=None, suggestions=[], blocked_path=str(tmp_path / "fe" / "x")))
    assert r.behavior == "deny" and r.message == "../fe is off limits for this project."


async def test_run_step_adds_allowed_folders_and_the_folder_hook(monkeypatch, tmp_path):
    from workbench.providers import claude
    seen = []

    class Client:
        def __init__(self, options): seen.append(options)
        async def connect(self): ...
        async def disconnect(self): ...
        async def query(self, p): ...
        async def receive_response(self):
            yield result()

    monkeypatch.setattr(claude, "ClaudeSDKClient", Client)
    fe, other = (tmp_path / "fe").resolve(), (tmp_path / "other").resolve()
    folders = [LinkedFolder(fe, "../fe", "read", "x"), LinkedFolder(other, "../other", "ask", "x")]

    async def on_event(e): ...
    async def ask(a): return "deny"
    await claude.ClaudeCodeProvider().run_step(StepRequest(1, "s", "go", tmp_path, folders, None, None), on_event, ask)
    [o] = seen
    assert o.add_dirs == [fe]
    [m] = o.hooks["PreToolUse"]
    assert m.hooks[0] is claude.deny_secrets and len(m.hooks) == 2 and m.on_failure == "block"
```

`tests/test_claude_live.py`, appended (skipped unless `WORKBENCH_LIVE=1`; it uses your own Claude Code login, and the plan never supplies credentials):
```python
async def test_reading_an_ask_folder_raises_a_folder_ask(tmp_path):
    from workbench.linked import LinkedFolder
    from workbench.providers.base import FolderAsk
    proj, fe = tmp_path / "p", tmp_path / "fe"
    proj.mkdir()
    fe.mkdir()
    (fe / "note.txt").write_text("hello", encoding="utf-8")
    asked = []

    async def on_event(e): ...
    async def ask(a):
        asked.append(a)
        return "allow_once"

    req = StepRequest(1, "s", f"Read the file {fe / 'note.txt'} and reply with its contents.", proj,
                      [LinkedFolder(fe.resolve(), "../fe", "ask", "x")], None, 0.5)
    r = await ClaudeCodeProvider().run_step(req, on_event, ask)
    assert r.ok and any(isinstance(a, FolderAsk) for a in asked)
```

- [ ] **Step 2: Run** `uv run pytest tests/test_claude_adapter.py -q`. Expected: FAIL (`cannot import name 'FolderGuard'`).

- [ ] **Step 3: Implement** in `src/workbench/providers/claude.py`

Extend the module docstring with a paragraph:
```
Linked folders (D13), against 0.2.189 types.py (2026-11-29):
- Folders set to read or rw in project settings go in add_dirs (--add-dir) from the start.
- FolderGuard.hook (PreToolUse, next to deny_secrets) denies "never" folders and writes into read-only ones before
  settings allow rules can shadow it, and answers "ask" for folders set to ask, so the call reaches can_use_tool.
- can_use_tool raises a FolderAsk; an allowed folder joins the session via PermissionResultAllow(updated_permissions=
  [PermissionUpdate(type="addDirectories", destination="session")]). ToolPermissionContext.blocked_path (a Bash
  command reaching outside the allowed directories) counts as a path too.
```
Imports:
- add `PermissionUpdate` to the `claude_agent_sdk.types` import inside the `try`;
- add `from workbench.linked import LinkedFolder, folder_of`;
- add `FolderAsk` to the `workbench.providers.base` import.

Replace `_touches_secret` and `deny_secrets` with the code below, then add `FolderGuard`:
```python
_READS = {"Read", "Grep", "Glob", "LS", "NotebookRead"}
_WRITES = {"Edit", "MultiEdit", "Write", "NotebookEdit"}


def _targets(tool: str, inp: dict) -> list[str]:
    """Every path-like argument; for Bash, the command's words with quotes removed (`.en''v` reads as .env).
    ponytail: no $'\\x..' or variable expansion."""
    vals = [str(inp[k]) for k in _PATH_KEYS if k in inp]
    if tool == "Bash":
        cmd = re.sub(r"[\"'`]", "", str(inp.get("command", "")))
        vals += [w for w in re.split(r"[\s;|&<>()=]+", cmd) if w]
    return vals


def _touches_secret(tool: str, inp: dict) -> bool:
    return any(is_secret_path(v) for v in _targets(tool, inp))


def _decide(decision: str, why: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                   "permissionDecisionReason": why}}


async def deny_secrets(inp: dict, tool_use_id: str | None, ctx) -> dict:
    """PreToolUse hook: runs before settings allow rules, so an "Always allow" cannot reach a secret."""
    return _decide("deny", SECRET_MSG) if _touches_secret(inp.get("tool_name", ""), inp.get("tool_input") or {}) else {}


class FolderGuard:
    """One step's linked folders. `level` starts at each folder's project setting, and an ask answered in this step
    raises it for the rest of the step (Decision 4). `setting` keeps the project setting: a folder set to read only
    refuses writes, while a folder set to ask asks again before its first write."""

    def __init__(self, cwd: Path, folders: list[LinkedFolder]):
        self.cwd, self.folders = Path(cwd), list(folders)
        self.setting = {f.path: f.access for f in self.folders}
        self.level = dict(self.setting)

    def add_dirs(self) -> list[Path]:
        return [f.path for f in self.folders if f.access in ("read", "rw")]

    def hit(self, tool: str, inp: dict, blocked: str | None = None) -> LinkedFolder | None:
        for t in _targets(tool, inp) + ([blocked] if blocked else []):
            f = folder_of(t, self.cwd, self.folders)
            if f is not None:
                return f
        return None

    def refusal(self, f: LinkedFolder, tool: str) -> str | None:
        lvl = self.level[f.path]
        if lvl == "never":
            return f"{f.shown} is off limits for this project."
        if lvl == "read" and tool in _WRITES and self.setting[f.path] != "ask":
            return f"{f.shown} is read only for this project."
        return None

    def must_ask(self, f: LinkedFolder, tool: str) -> bool:
        lvl = self.level[f.path]
        return lvl == "ask" or (lvl == "read" and tool in _WRITES)

    async def hook(self, inp: dict, tool_use_id: str | None, ctx) -> dict:
        tool, ti = inp.get("tool_name", ""), inp.get("tool_input") or {}
        f = self.hit(tool, ti)
        if f is None:
            return {}
        why = self.refusal(f, tool)
        if why:
            return _decide("deny", why)
        # "ask" sends the call to can_use_tool even when a settings rule would allow it: the folder card, or for
        # a command in a read-only folder the ordinary command card
        if self.must_ask(f, tool) or (self.level[f.path] == "read" and tool not in _READS):
            return _decide("ask", f"linked folder {f.shown}")
        return {}
```
Replace `make_can_use_tool` with:
```python
def make_can_use_tool(step_id: str, ask: Ask, guard: FolderGuard | None = None):
    async def can_use_tool(tool: str, inp: dict, ctx):
        if _touches_secret(tool, inp):
            return PermissionResultDeny(message=SECRET_MSG)
        f = guard.hit(tool, inp, getattr(ctx, "blocked_path", None)) if guard else None
        if f is not None:
            why = guard.refusal(f, tool)
            if why:
                return PermissionResultDeny(message=why)
            write = tool in _WRITES
            if guard.must_ask(f, tool):
                if await ask(FolderAsk(step_id, f, write, tool)) == "deny":
                    return PermissionResultDeny(message=f"The person running this pipeline did not allow {f.shown}.")
                guard.level[f.path] = "rw" if write else "read"
            if tool in _READS or write:
                return PermissionResultAllow(updated_permissions=[PermissionUpdate(
                    type="addDirectories", directories=[str(f.path)], destination="session")])
        d = await ask(PermissionAsk(step_id, tool, inp, rule_for(tool, inp)))
        if d == "deny":
            return PermissionResultDeny(message="The person running this pipeline declined this action.")
        return PermissionResultAllow()
    return can_use_tool
```
In `ClaudeCodeProvider`, change `_options` and `run_step`:
```python
    def _options(self, cwd: Path, can_use_tool=None, add_dirs=(), resume=None, budget=None, folder_hook=None):
        hooks = [deny_secrets] + ([folder_hook] if folder_hook else [])
        return ClaudeAgentOptions(
            cwd=cwd, setting_sources=["user", "project", "local"], can_use_tool=can_use_tool,
            add_dirs=list(add_dirs), resume=resume, max_budget_usd=budget, permission_mode="default",
            hooks={"PreToolUse": [HookMatcher(hooks=hooks, on_failure="block")]})
```
and in `run_step` replace the `client = ClaudeSDKClient(...)` statement with:
```python
        guard = FolderGuard(req.cwd, req.folders)
        client = ClaudeSDKClient(self._options(req.cwd, make_can_use_tool(req.step_id, ask, guard), guard.add_dirs(),
                                               req.resume_session, req.budget_usd,
                                               guard.hook if req.folders else None))
```

- [ ] **Step 4: Run** `uv run pytest tests/test_claude_adapter.py -q`, then `uv run pytest -q`. Expected: PASS. The existing `test_secret_hook_is_on_every_client` still sees exactly `[deny_secrets]`, because it passes no folders. Optional, at your own cost and with your own login: `WORKBENCH_LIVE=1 uv run pytest tests/test_claude_live.py -q`.
- [ ] **Step 5: Commit**

```bash
git add src/workbench/providers/claude.py tests/test_claude_adapter.py tests/test_claude_live.py
git commit -m "feat(claude): linked folders: add-dir when allowed, ask on first touch, never and read-only enforced"
```

---

### Task 4: CLI provider base and Codex [tier: haiku]

**Files:**
- Create: `src/workbench/providers/cli.py`, `src/workbench/providers/codex.py`
- Test: `tests/test_codex.py`

**Interfaces:**
- Consumes: Task 2's `kill_tree`, `StepRequest.folders` and `AgentEvent`/`StepResult`.
- Produces:
  - `providers.cli.Acc(session, tokens, summary, error, plain)` and `tool(verb, target, meta=None) -> AgentEvent`.
  - `CliProvider(base: list[str] | None = None)`. `base` replaces the PATH lookup, and tests pass `[sys.executable, stub]`. Its attributes and methods:
    - `name`, `exe`, `label`;
    - `available()`, `steer()` (raises `ValueError`), `cancel()`;
    - `_run(args, stdin, cwd, on_event, key) -> StepResult`;
    - the hooks `parse(obj, acc)` and `session_from(acc, stderr)`.
  - `providers.codex.CodexProvider(base=None)` and `parse_codex(obj, acc) -> list[AgentEvent]`.

- [ ] **Step 1: Write the failing tests** in `tests/test_codex.py`

```python
import asyncio
import json
import sys
import textwrap

import pytest

from workbench.linked import LinkedFolder
from workbench.providers.base import StepRequest
from workbench.providers.cli import Acc
from workbench.providers.codex import CodexProvider, parse_codex

THREAD = {"type": "thread.started", "thread_id": "th-1"}
LINES = [
    THREAD, {"type": "turn.started"},
    {"type": "item.completed", "item": {"id": "i0", "type": "reasoning", "text": "Look at the fee table first."}},
    {"type": "item.completed", "item": {"id": "i1", "type": "command_execution", "command": "mvn -q test",
                                        "aggregated_output": "ok", "exit_code": 0, "status": "completed"}},
    {"type": "item.completed", "item": {"id": "i2", "type": "file_change", "status": "completed",
                                        "changes": [{"path": "a.py", "kind": "update"}, {"path": "b.py", "kind": "add"}]}},
    {"type": "item.completed", "item": {"id": "i3", "type": "mcp_tool_call", "server": "jira", "tool": "jira_read",
                                        "status": "completed"}},
    {"type": "item.completed", "item": {"id": "i4", "type": "agent_message", "text": "Done: 2 files changed."}},
    {"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 20}},
]
PROMPT = 'Fix the fee cap.\nUse "quotes" & 100% care.'


def stub(tmp_path, lines, code=0, stderr="", sleep=0):
    """A stand-in for the CLI: records argv and stdin in call.json, prints `lines` (dicts as JSON)."""
    f = tmp_path / "stub.py"
    f.write_text(textwrap.dedent(f"""
        import json, sys, time
        json.dump({{"argv": sys.argv[1:], "stdin": sys.stdin.read()}}, open({str(tmp_path / 'call.json')!r}, "w"))
        for l in {lines!r}:
            print(json.dumps(l) if isinstance(l, dict) else l, flush=True)
        time.sleep({sleep})
        sys.stderr.write({stderr!r})
        sys.exit({code})
    """), encoding="utf-8")
    return [sys.executable, str(f)]


def call(tmp_path):
    return json.loads((tmp_path / "call.json").read_text())


def req(tmp_path, folders=(), resume=None):
    cwd = tmp_path / "proj"
    cwd.mkdir(exist_ok=True)
    return StepRequest(1, "impl", PROMPT, cwd, list(folders), resume, 5.0)


async def collect(p, r):
    seen = []

    async def on_event(e):
        seen.append(e)

    async def ask(a):
        raise AssertionError("CLI providers never ask")

    return await p.run_step(r, on_event, ask), seen


def test_parse_codex_events():
    acc = Acc()
    evs = [e for line in LINES for e in parse_codex(line, acc)]
    assert [(e.kind, e.data) for e in evs] == [
        ("session", {"session_id": "th-1"}),
        ("thinking", {"text": "Look at the fee table first."}),
        ("tool", {"verb": "Ran", "target": "mvn -q test", "meta": "exit 0", "diff": None}),
        ("tool", {"verb": "Edited", "target": "a.py", "meta": None, "diff": None}),
        ("tool", {"verb": "Created", "target": "b.py", "meta": None, "diff": None}),
        ("tool", {"verb": "Called", "target": "jira_read", "meta": "jira", "diff": None}),
        ("text", {"text": "Done: 2 files changed."})]
    assert (acc.session, acc.tokens, acc.summary, acc.error) == ("th-1", 120, "Done: 2 files changed.", None)


def test_parse_codex_failures_and_unknowns():
    acc = Acc()
    assert parse_codex({"type": "item.started", "item": {"type": "command_execution", "command": "x"}}, acc) == []
    assert parse_codex({"type": "item.completed", "item": {"type": "something_new"}}, acc) == []
    parse_codex({"type": "turn.failed", "error": {"message": "stream disconnected"}}, acc)
    assert acc.error == "stream disconnected"


async def test_run_step_streams_and_passes_prompt_on_stdin(tmp_path):
    fe, ro = tmp_path / "fe", tmp_path / "ro"
    folders = [LinkedFolder(fe, "../fe", "rw", "x"), LinkedFolder(ro, "../ro", "read", "x"),
               LinkedFolder(tmp_path / "no", "../no", "ask", "x")]
    res, seen = await collect(CodexProvider(stub(tmp_path, LINES)), req(tmp_path, folders))
    assert (res.ok, res.session_id, res.cost_usd, res.tokens, res.summary) == (True, "th-1", 0.0, 120, "Done: 2 files changed.")
    assert seen[0].kind == "session" and len(seen) == 7
    c = call(tmp_path)
    assert c["stdin"] == PROMPT
    assert c["argv"] == ["exec", "--json", "--skip-git-repo-check", "--sandbox", "workspace-write",
                         "-C", str(tmp_path / "proj"), "--add-dir", str(fe), "-"]


async def test_resume_and_follow_up_use_exec_resume(tmp_path):
    p = CodexProvider(stub(tmp_path, LINES))
    await collect(p, req(tmp_path, resume="th-0"))
    assert call(tmp_path)["argv"][-3:] == ["resume", "th-0", "-"]

    async def on_event(e): ...
    r = await p.follow_up("th-1", tmp_path, "Why a.py?", on_event)
    c = call(tmp_path)
    assert c["argv"][-3:] == ["resume", "th-1", "-"] and c["stdin"] == "Why a.py?" and r.session_id == "th-1"


async def test_cli_failure_reports_stderr_tail(tmp_path):
    p = CodexProvider(stub(tmp_path, ["not json", THREAD], code=1, stderr="line1\nError: not logged in\n"))
    res, seen = await collect(p, req(tmp_path))
    assert not res.ok and res.session_id == "th-1" and res.error == "Error: not logged in"
    assert [e.kind for e in seen] == ["session"]


async def test_turn_failed_fails_the_step_even_with_exit_0(tmp_path):
    p = CodexProvider(stub(tmp_path, [THREAD, {"type": "turn.failed", "error": {"message": "quota exceeded"}}]))
    res, _ = await collect(p, req(tmp_path))
    assert not res.ok and res.error == "quota exceeded"


async def test_cancel_kills_the_cli(tmp_path):
    p = CodexProvider(stub(tmp_path, [THREAD], sleep=30))
    t = asyncio.create_task(collect(p, req(tmp_path)))
    for _ in range(1000):
        if p._procs:
            break
        await asyncio.sleep(0.01)
    await p.cancel(1, "impl")
    res, _ = await asyncio.wait_for(t, 10)
    assert not res.ok and res.error == "cancelled"


async def test_steer_is_refused_in_plain_words():
    with pytest.raises(ValueError, match="Codex can't take messages during a step. Ask it a follow-up"):
        await CodexProvider().steer(1, "impl", "hi")


def test_available_follows_path(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert CodexProvider().available() == (False, "codex was not found on PATH")
    monkeypatch.setattr("shutil.which", lambda name: "C:/bin/codex.cmd")
    assert CodexProvider().available() == (True, "C:/bin/codex.cmd")


async def test_missing_cli_fails_the_step_without_spawning(monkeypatch, tmp_path):
    monkeypatch.setattr("shutil.which", lambda name: None)
    res, _ = await collect(CodexProvider(), req(tmp_path))
    assert not res.ok and res.error == "codex was not found on PATH"
```

- [ ] **Step 2: Run** `uv run pytest tests/test_codex.py -q`. Expected: FAIL (`No module named 'workbench.providers.cli'`).

- [ ] **Step 3: Implement**

`src/workbench/providers/cli.py`:
```python
"""Agents driven as a command-line program that prints JSON lines: Codex and GitHub Copilot.

Neither CLI can stop mid-step to ask (Decision 1), so these providers never call `ask`, and a message during a step
is refused. No prompt ever goes on the command line: on Windows these CLIs are often npm .cmd shims, and cmd.exe
would read quotes, & and % in a prompt as its own syntax."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from workbench.pipeline import AgentName
from workbench.procs import kill_tree
from workbench.providers.base import AgentEvent, OnEvent, StepResult


@dataclass
class Acc:
    """What a run's lines have told us so far."""
    session: str | None = None
    tokens: int = 0
    summary: str = ""
    error: str | None = None
    plain: list[str] = field(default_factory=list)  # stdout lines that were not JSON


def tool(verb: str, target: str, meta: str | None = None) -> AgentEvent:
    return AgentEvent("tool", {"verb": verb, "target": target, "meta": meta, "diff": None})


def _tail(text: str) -> str:
    return next((ln.strip() for ln in reversed(text.splitlines()) if ln.strip()), "")[:500]


class CliProvider:
    name: AgentName
    exe: str    # looked up on PATH
    label: str  # as the person reads it

    def __init__(self, base: list[str] | None = None):
        self.base = base  # a command to run instead of `exe` from PATH (tests: a Python stub)
        self._procs: dict[tuple, asyncio.subprocess.Process] = {}
        self._cancelled: set[tuple] = set()

    def _cmd(self) -> list[str] | None:
        if self.base:
            return list(self.base)
        found = shutil.which(self.exe)
        return [found] if found else None

    def available(self) -> tuple[bool, str]:
        cmd = self._cmd()
        return (True, cmd[-1]) if cmd else (False, f"{self.exe} was not found on PATH")

    def parse(self, obj: dict, acc: Acc) -> list[AgentEvent]:
        raise NotImplementedError

    def session_from(self, acc: Acc, stderr: str) -> str | None:
        return None

    async def steer(self, run_id: int, step_id: str, text: str) -> None:
        raise ValueError(f"{self.label} can't take messages during a step. Ask it a follow-up when the step finishes.")

    async def cancel(self, run_id: int, step_id: str) -> None:
        key = (run_id, step_id)
        proc = self._procs.get(key)
        if proc is not None:
            self._cancelled.add(key)
            kill_tree(proc)

    async def _run(self, args: list[str], stdin: str | None, cwd: Path, on_event: OnEvent, key: tuple) -> StepResult:
        cmd = self._cmd()
        if cmd is None:
            return StepResult(False, None, 0.0, 0, "", error=self.available()[1])
        acc = Acc()
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, *args, cwd=cwd, limit=1 << 24, start_new_session=os.name != "nt",
                stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except OSError as e:
            return StepResult(False, None, 0.0, 0, "", error=f"could not start {self.exe}: {e}")
        self._procs[key] = proc
        errs = asyncio.create_task(proc.stderr.read())
        try:
            if stdin is not None:
                try:
                    proc.stdin.write(stdin.encode("utf-8"))
                    await proc.stdin.drain()
                    proc.stdin.close()
                except (BrokenPipeError, ConnectionResetError):
                    pass  # the CLI exited early; its stderr says why
            async for raw in proc.stdout:
                line = raw.decode("utf-8", errors="replace").strip()
                try:
                    obj = json.loads(line)
                except ValueError:
                    obj = None
                if not isinstance(obj, dict):
                    if line:
                        acc.plain.append(line)
                    continue
                for e in self.parse(obj, acc):
                    await on_event(e)
            code = await proc.wait()
            err = (await errs).decode("utf-8", errors="replace")
        except BaseException:  # cancelled (stop) or on_event failed: the CLI must not outlive the step
            kill_tree(proc)
            errs.cancel()
            raise
        finally:
            self._procs.pop(key, None)
        acc.session = acc.session or self.session_from(acc, err)
        if key in self._cancelled:
            self._cancelled.discard(key)
            return StepResult(False, acc.session, 0.0, acc.tokens, acc.summary[:500], error="cancelled")
        ok = code == 0 and acc.error is None
        why = None if ok else acc.error or _tail(err) or f"{self.exe} exited with code {code}"
        return StepResult(ok, acc.session, 0.0, acc.tokens, acc.summary[:500], why)
```

`src/workbench/providers/codex.py`:
```python
"""Codex provider: `codex exec --json`, one process per step. Assumptions (Codex docs, 2026-11-29):

- The prompt goes on stdin (`-`). `--skip-git-repo-check`: a workbench project need not be a git repo.
- `--sandbox workspace-write` (Decision 1): Codex may change files in the step's folder and in linked folders set
  to read and write (`--add-dir`), with no network. Exec mode never stops to ask. Its sandbox lets it read
  anywhere, so "read only" and "never" cannot keep it out of a folder; folders set to ask are not passed.
- `codex exec [options] resume <id> -` continues a session (resume after a failure, follow-ups).
- Events: thread.started{thread_id}, turn.completed{usage}, turn.failed{error.message}, error{message},
  item.completed{item: agent_message | reasoning | command_execution | file_change | mcp_tool_call | web_search}.
  Unknown types are skipped. Codex reports tokens, not dollars: cost is 0.
"""
from __future__ import annotations

from pathlib import Path

from workbench.pipeline import AgentName
from workbench.providers.base import AgentEvent, Ask, OnEvent, StepRequest, StepResult
from workbench.providers.cli import Acc, CliProvider, tool

_CHANGE = {"add": "Created", "update": "Edited", "delete": "Deleted"}


def parse_codex(obj: dict, acc: Acc) -> list[AgentEvent]:
    t = obj.get("type")
    if t == "thread.started" and obj.get("thread_id"):
        acc.session = str(obj["thread_id"])
        return [AgentEvent("session", {"session_id": acc.session})]
    if t == "turn.completed":
        u = obj.get("usage") or {}
        acc.tokens += int(u.get("input_tokens") or 0) + int(u.get("output_tokens") or 0)
        return []
    if t == "turn.failed":
        acc.error = str((obj.get("error") or {}).get("message") or "Codex stopped the turn")
        return []
    if t == "error":
        acc.error = str(obj.get("message") or "Codex reported an error")
        return []
    if t != "item.completed":
        return []
    it = obj.get("item") or {}
    k = it.get("type") or it.get("item_type")
    if k == "agent_message":
        acc.summary = str(it.get("text", ""))
        return [AgentEvent("text", {"text": acc.summary})]
    if k == "reasoning":
        return [AgentEvent("thinking", {"text": str(it.get("text", ""))})]
    if k == "command_execution":
        code = it.get("exit_code")
        return [tool("Ran", str(it.get("command", "")), None if code is None else f"exit {code}")]
    if k == "file_change":
        return [tool(_CHANGE.get(c.get("kind"), "Changed"), str(c.get("path", ""))) for c in it.get("changes") or []]
    if k == "mcp_tool_call":
        return [tool("Called", str(it.get("tool", "")), it.get("server"))]
    if k == "web_search":
        return [tool("Searched the web for", str(it.get("query", "")))]
    return []


class CodexProvider(CliProvider):
    name: AgentName = "codex"
    exe = "codex"
    label = "Codex"

    def parse(self, obj: dict, acc: Acc) -> list[AgentEvent]:
        return parse_codex(obj, acc)

    def _args(self, cwd: Path, dirs: list[Path], resume: str | None) -> list[str]:
        args = ["exec", "--json", "--skip-git-repo-check", "--sandbox", "workspace-write", "-C", str(cwd)]
        for d in dirs:
            args += ["--add-dir", str(d)]
        if resume:
            args += ["resume", resume]
        return args + ["-"]

    async def run_step(self, req: StepRequest, on_event: OnEvent, ask: Ask) -> StepResult:
        dirs = [f.path for f in req.folders if f.access == "rw"]
        return await self._run(self._args(req.cwd, dirs, req.resume_session), req.prompt, req.cwd, on_event,
                               (req.run_id, req.step_id))

    async def follow_up(self, session_id: str, cwd: Path, text: str, on_event: OnEvent) -> StepResult:
        r = await self._run(self._args(cwd, [], session_id), text, cwd, on_event, ("follow-up", session_id))
        if r.session_id is None:
            r.session_id = session_id
        return r
```

- [ ] **Step 4: Run** `uv run pytest tests/test_codex.py -q`. Expected: PASS.
- [ ] **Step 5: Commit**

```bash
git add src/workbench/providers/cli.py src/workbench/providers/codex.py tests/test_codex.py
git commit -m "feat: Codex provider over codex exec --json, sandboxed, prompt on stdin"
```

---

### Task 5: GitHub Copilot provider [tier: haiku]

**Files:**
- Create: `src/workbench/providers/copilot.py`
- Test: `tests/test_copilot.py`

**Interfaces:**
- Consumes: Task 4's `CliProvider`, `Acc` and `tool`, and `paths.app_home`.
- Produces: `CopilotProvider(base=None, prompts: Path | None = None)` (prompts default to `app_home() / "prompts"`) and `parse_copilot(obj, acc) -> list[AgentEvent]`.

- [ ] **Step 1: Write the failing tests** in `tests/test_copilot.py`

```python
import json
import sys
import textwrap

from workbench.linked import LinkedFolder
from workbench.providers.base import StepRequest
from workbench.providers.cli import Acc
from workbench.providers.copilot import CopilotProvider, parse_copilot

# Copilot's JSONL schema is not published: these lines are the shape parse_copilot assumes.
LINES = [
    {"type": "session.start", "data": {"sessionId": "cp-123456"}},
    {"type": "assistant.reasoning", "data": {"content": "Check the tests first."}},
    {"type": "tool.execution_start", "data": {"toolName": "bash", "arguments": {"command": "npm test"}}},
    {"type": "tool.execution_start", "data": {"toolName": "edit", "arguments": {"path": "src/a.ts"}}},
    {"type": "assistant.message_delta", "data": {"deltaContent": "Do"}},
    {"type": "assistant.message", "data": {"content": "Done: fixed the test."}},
    {"type": "result", "usage": {"inputTokens": 10, "outputTokens": 5}},
    {"type": "brand.new.thing", "data": {"x": 1}},
]
PROMPT = 'Fix it. "Quotes" & 100% sure'


def stub(tmp_path, lines, stderr=""):
    """Records argv and the prompt file's text that -p names, then prints `lines`."""
    f = tmp_path / "stub.py"
    f.write_text(textwrap.dedent(f"""
        import json, re, sys
        a = sys.argv[1:]
        m = re.search(r"in the file (.+\\.md)\\. Read", a[1])
        json.dump({{"argv": a, "prompt": open(m.group(1), encoding="utf-8").read()}}, open({str(tmp_path / 'call.json')!r}, "w"))
        for l in {lines!r}:
            print(json.dumps(l), flush=True)
        sys.stderr.write({stderr!r})
    """), encoding="utf-8")
    return [sys.executable, str(f)]


def call(tmp_path):
    return json.loads((tmp_path / "call.json").read_text())


async def on_event(e): ...


def test_parse_copilot_reads_what_it_knows():
    acc = Acc()
    evs = [e for line in LINES for e in parse_copilot(line, acc)]
    assert [(e.kind, e.data) for e in evs] == [
        ("session", {"session_id": "cp-123456"}),
        ("thinking", {"text": "Check the tests first."}),
        ("tool", {"verb": "Ran", "target": "npm test", "meta": None, "diff": None}),
        ("tool", {"verb": "Edited", "target": "src/a.ts", "meta": None, "diff": None}),
        ("text", {"text": "Done: fixed the test."})]
    assert (acc.tokens, acc.summary, acc.error) == (15, "Done: fixed the test.", None)
    parse_copilot({"type": "session.error", "data": {"message": "Not logged in"}}, acc)
    assert acc.error == "Not logged in"


async def test_run_step_flags_prompt_file_and_folders(tmp_path):
    prompts, fe, ro = tmp_path / "prompts", tmp_path / "fe", tmp_path / "ro"
    folders = [LinkedFolder(fe, "../fe", "rw", "x"), LinkedFolder(ro, "../ro", "read", "x"),
               LinkedFolder(tmp_path / "a", "../a", "ask", "x"), LinkedFolder(tmp_path / "n", "../n", "never", "x")]
    cwd = tmp_path / "proj"
    cwd.mkdir()
    p = CopilotProvider(stub(tmp_path, LINES), prompts=prompts)
    res = await p.run_step(StepRequest(1, "impl", PROMPT, cwd, folders, None, 5.0), on_event, None)
    c = call(tmp_path)
    assert c["prompt"] == PROMPT and c["argv"][0] == "-p" and str(prompts / "1-impl.md") in c["argv"][1]
    assert c["argv"][2:] == ["--output-format=json", "--no-ask-user", "--allow-tool=read,write",
                             f"--add-dir={prompts}", f"--add-dir={fe}", f"--add-dir={ro}"]
    assert (res.ok, res.session_id, res.tokens, res.summary) == (True, "cp-123456", 15, "Done: fixed the test.")
    assert list(prompts.iterdir()) == []  # the prompt file is gone after the call


async def test_session_from_resume_hint_and_follow_up(tmp_path):
    p = CopilotProvider(stub(tmp_path, [{"type": "assistant.message", "data": {"content": "Hi."}}],
                             stderr="Resume this session with copilot --resume=cp-999999\n"), prompts=tmp_path / "prompts")
    cwd = tmp_path / "proj"
    cwd.mkdir()
    res = await p.run_step(StepRequest(1, "impl", "go", cwd, [], None, 5.0), on_event, None)
    assert res.ok and res.session_id == "cp-999999"
    r = await p.follow_up("cp-999999", cwd, "Why?", on_event)
    c = call(tmp_path)
    assert c["argv"][-1] == "--resume=cp-999999" and c["prompt"] == "Why?" and r.session_id == "cp-999999"


def test_available_follows_path(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert CopilotProvider().available() == (False, "copilot was not found on PATH")
```

- [ ] **Step 2: Run** `uv run pytest tests/test_copilot.py -q`. Expected: FAIL (`No module named 'workbench.providers.copilot'`).

- [ ] **Step 3: Implement** `src/workbench/providers/copilot.py`

```python
"""GitHub Copilot provider: `copilot -p … --output-format=json`. Assumptions (GitHub's programmatic reference, 2026-11-29):

- `--no-ask-user`: never wait for input. `--allow-tool=read,write` (Decision 1): file tools only, so shell commands
  and URLs are denied, because -p mode can't ask. `--add-dir` for each folder it may use; Copilot's path check
  covers reads and writes alike, so a folder allowed "read only" can be written by Copilot too. Folders set to
  ask or never are not passed.
- The prompt goes into a file under app home and -p names that file: no prompt on the command line.
  ponytail: an app-home path containing % would still be expanded by a .cmd shim.
- `--resume=<id>` continues a session. The id comes from an event's sessionId, else from the
  "copilot --resume=<id>" hint Copilot prints when it ends.
- The JSONL schema is not published: parse_copilot reads what it recognises by type-name pattern (assistant
  message / reasoning, tool *start*, *error, usage) and skips the rest. Copilot reports no dollars: cost is 0.
"""
from __future__ import annotations

import re
from pathlib import Path

from workbench.paths import app_home
from workbench.pipeline import AgentName
from workbench.providers.base import AgentEvent, Ask, OnEvent, StepRequest, StepResult
from workbench.providers.cli import Acc, CliProvider, tool

_RESUME = re.compile(r"--resume[= ]([\w-]{6,})")
_VERBS = {"bash": "Ran", "shell": "Ran", "powershell": "Ran", "view": "Read", "read": "Read", "edit": "Edited",
          "str_replace": "Edited", "create": "Created", "write": "Created"}
_ARG_KEYS = ("command", "path", "file_path", "pattern", "url")


def _text(d: dict) -> str | None:
    v = d.get("content", d.get("text"))
    return v if isinstance(v, str) and v else None


def parse_copilot(obj: dict, acc: Acc) -> list[AgentEvent]:
    t = str(obj.get("type", "")).lower()
    d = obj["data"] if isinstance(obj.get("data"), dict) else obj
    out: list[AgentEvent] = []
    sid = d.get("sessionId") or obj.get("sessionId")
    if isinstance(sid, str) and sid and sid != acc.session:
        acc.session = sid
        out.append(AgentEvent("session", {"session_id": sid}))
    u = d.get("usage")
    if isinstance(u, dict):
        acc.tokens += sum(v for k, v in u.items() if isinstance(v, int) and "token" in k.lower() and "cache" not in k.lower())
    if "delta" in t:  # streamed chunks: the whole message follows
        return out
    text = _text(d)
    if t.startswith("assistant") and "reason" in t and text:
        out.append(AgentEvent("thinking", {"text": text}))
    elif t.startswith("assistant") and "message" in t and text:
        acc.summary = text
        out.append(AgentEvent("text", {"text": text}))
    elif "tool" in t and "start" in t:
        name = str(d.get("toolName") or d.get("name") or "tool")
        args = d.get("arguments") if isinstance(d.get("arguments"), dict) else {}
        out.append(tool(_VERBS.get(name.lower(), name), next((str(args[k]) for k in _ARG_KEYS if k in args), "")))
    elif t == "error" or t.endswith(".error"):
        acc.error = text or str(d.get("message") or "GitHub Copilot reported an error")
    return out


class CopilotProvider(CliProvider):
    name: AgentName = "github-copilot"
    exe = "copilot"
    label = "GitHub Copilot"

    def __init__(self, base: list[str] | None = None, prompts: Path | None = None):
        super().__init__(base)
        self.prompts = prompts

    def parse(self, obj: dict, acc: Acc) -> list[AgentEvent]:
        return parse_copilot(obj, acc)

    def session_from(self, acc: Acc, stderr: str) -> str | None:
        m = _RESUME.search("\n".join(acc.plain) + "\n" + stderr)
        return m.group(1) if m else None

    def _prompt_file(self, name: str, text: str) -> Path:
        d = self.prompts or app_home() / "prompts"
        d.mkdir(parents=True, exist_ok=True)
        f = d / (re.sub(r"[^\w.-]", "_", name) + ".md")
        f.write_text(text, encoding="utf-8")
        return f

    def _args(self, f: Path, dirs: list[Path], resume: str | None) -> list[str]:
        args = ["-p", f"Your instructions for this step are in the file {f}. Read that file, then do what it says.",
                "--output-format=json", "--no-ask-user", "--allow-tool=read,write", f"--add-dir={f.parent}"]
        args += [f"--add-dir={d}" for d in dirs]
        return args + ([f"--resume={resume}"] if resume else [])

    async def _go(self, name: str, text: str, dirs: list[Path], resume: str | None, cwd: Path,
                  on_event: OnEvent, key: tuple) -> StepResult:
        f = self._prompt_file(name, text)
        try:
            return await self._run(self._args(f, dirs, resume), None, cwd, on_event, key)
        finally:
            f.unlink(missing_ok=True)

    async def run_step(self, req: StepRequest, on_event: OnEvent, ask: Ask) -> StepResult:
        dirs = [f.path for f in req.folders if f.access in ("read", "rw")]
        return await self._go(f"{req.run_id}-{req.step_id}", req.prompt, dirs, req.resume_session, req.cwd,
                              on_event, (req.run_id, req.step_id))

    async def follow_up(self, session_id: str, cwd: Path, text: str, on_event: OnEvent) -> StepResult:
        r = await self._go(f"follow-{session_id}", text, [], session_id, cwd, on_event, ("follow-up", session_id))
        if r.session_id is None:
            r.session_id = session_id
        return r
```

- [ ] **Step 4: Run** `uv run pytest tests/test_copilot.py -q`. Expected: PASS.
- [ ] **Step 5: Commit**

```bash
git add src/workbench/providers/copilot.py tests/test_copilot.py
git commit -m "feat: GitHub Copilot provider over copilot -p --output-format=json, file tools only"
```

---

### Task 6: Wire the providers; project settings API [tier: haiku]

**Files:**
- Modify: `src/workbench/cli.py`, `src/workbench/api.py`
- Test: `tests/test_settings_api.py` (new), `tests/test_cli.py`

**Interfaces:**
- Consumes: Tasks 1, 4 and 5.
- Produces these HTTP routes (all token-guarded like the rest):
  - `GET /api/projects/{key}/settings` returns `{agent: AgentName, linked: [{path, shown, name, access, source, quote}]}`.
  - `PUT /api/projects/{key}/agent` with `{agent}` returns `{agent}`. An unknown agent gets 422.
  - `PUT /api/projects/{key}/linked` with `{path, access}` returns the folder JSON. A bad path gets 400 `{error}`, and a bad access level gets 422.
  - `GET /api/home`: each line gains `agent`.
- `build_services(home, demo=False)` registers `claude-code`, `codex` and `github-copilot`.

- [ ] **Step 1: Write the failing tests**

`tests/test_settings_api.py`:
```python
import pytest
import yaml
from fastapi.testclient import TestClient

from workbench.api import Services, create_app
from workbench.bus import EventBus
from workbench.engine.runner import Runner
from workbench.providers.codex import CodexProvider
from workbench.providers.copilot import CopilotProvider
from workbench.providers.fake import FakeProvider
from workbench.slots import SlotLocks
from workbench.store import Store

TOKEN = "tok"


@pytest.fixture
def tree(tmp_path):
    proj = (tmp_path / "broker").resolve()
    proj.mkdir()
    (tmp_path / "broker-frontend").mkdir()
    (tmp_path / "contracts").mkdir()
    (proj / "CLAUDE.md").write_text("The frontend lives in ../broker-frontend\n", encoding="utf-8")
    return proj


@pytest.fixture
def api(home, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)  # neither CLI is installed here
    store = Store(home)
    providers = {"claude-code": FakeProvider({}), "codex": CodexProvider(), "github-copilot": CopilotProvider()}
    app = create_app(TOKEN, 4567, Services(store, Runner(store, providers, SlotLocks(), EventBus(), home / "checkpoints.sqlite")))
    with TestClient(app, base_url="http://127.0.0.1:4567", headers={"X-Workbench-Token": TOKEN}) as c:
        yield c


def open_(api, path):
    return api.post("/api/projects", json={"path": str(path)}).json()["key"]


def test_settings_default_agent_and_suggested_folder(api, tree):
    key = open_(api, tree)
    r = api.get(f"/api/projects/{key}/settings").json()
    assert r["agent"] == "claude-code"
    assert r["linked"] == [{"path": str((tree.parent / "broker-frontend").resolve()), "shown": "../broker-frontend",
                            "name": "broker-frontend", "access": "ask", "source": "From CLAUDE.md, line 1",
                            "quote": "The frontend lives in ../broker-frontend"}]


def test_set_agent_shows_on_home(api, tree):
    key = open_(api, tree)
    assert api.put(f"/api/projects/{key}/agent", json={"agent": "codex"}).json() == {"agent": "codex"}
    assert api.get(f"/api/projects/{key}/settings").json()["agent"] == "codex"
    assert api.get("/api/home").json()["lines"][0]["agent"] == "codex"
    assert api.put(f"/api/projects/{key}/agent", json={"agent": "gpt"}).status_code == 422


def test_link_folder_by_hand_and_change_access(api, tree):
    key = open_(api, tree)
    r = api.put(f"/api/projects/{key}/linked", json={"path": "../contracts", "access": "read"})
    assert r.status_code == 200 and (r.json()["shown"], r.json()["source"]) == ("../contracts", "Added by you")
    api.put(f"/api/projects/{key}/linked", json={"path": "../broker-frontend", "access": "never"})
    got = [(f["shown"], f["access"], f["source"]) for f in api.get(f"/api/projects/{key}/settings").json()["linked"]]
    assert got == [("../contracts", "read", "Added by you"), ("../broker-frontend", "never", "From CLAUDE.md, line 1")]


@pytest.mark.parametrize("path,msg", [
    ("../nope", "Folder not found: ../nope"),
    (".", "That folder is inside this project, so its agents can already reach it.")])
def test_link_folder_refusals(api, tree, path, msg):
    key = open_(api, tree)
    r = api.put(f"/api/projects/{key}/linked", json={"path": path, "access": "read"})
    assert (r.status_code, r.json()["error"]) == (400, msg)
    assert api.put(f"/api/projects/{key}/linked", json={"path": "../contracts", "access": "sometimes"}).status_code == 422


def test_agents_report_missing_cli_and_start_is_refused(api, tree):
    agents = {a["name"]: a for a in api.get("/api/agents").json()}
    assert agents["codex"] == {"name": "codex", "label": "Codex", "available": False,
                               "reason": "codex was not found on PATH"}
    assert agents["github-copilot"]["available"] is False
    (tree / ".codex/pipelines").mkdir(parents=True)
    (tree / ".codex/pipelines/p.yaml").write_text(yaml.safe_dump(
        {"name": "P", "agent": "codex", "steps": [{"id": "a", "name": "A", "type": "agent", "prompt": "x"}]}),
        encoding="utf-8")
    key = open_(api, tree)
    r = api.post(f"/api/projects/{key}/runs", json={"pipeline_file": ".codex/pipelines/p.yaml", "title": "t"})
    assert (r.status_code, r.json()["error"]) == (400, "Codex not found: codex was not found on PATH")
```

`tests/test_cli.py`, appended:
```python
def test_real_services_wire_all_three_agents(tmp_path):
    from workbench.cli import build_services
    s = build_services(tmp_path, demo=False)
    assert sorted(s.runner.providers) == ["claude-code", "codex", "github-copilot"]
```

- [ ] **Step 2: Run** `uv run pytest tests/test_settings_api.py tests/test_cli.py -q`. Expected: FAIL (404 on `/settings`; the providers list has one entry).

- [ ] **Step 3: Implement**

`src/workbench/cli.py`: import `CodexProvider` and `CopilotProvider`, and replace the non-demo line with:
```python
        providers = {"claude-code": ClaudeCodeProvider(), "codex": CodexProvider(), "github-copilot": CopilotProvider()}
```

`src/workbench/api.py`:
- Imports: `from typing import Literal`, `from .linked import LinkedFolder, check_folder, linked_folders, set_access`, and `AgentName` added to the `.pipeline` import.
- Next to the other body models:
```python
class AgentChoice(BaseModel):
    agent: AgentName


class FolderAccess(BaseModel):
    path: str
    access: Literal["ask", "read", "rw", "never"]


def _folder_json(f: LinkedFolder) -> dict:
    return {"path": str(f.path), "shown": f.shown, "name": f.name, "access": f.access, "source": f.source,
            "quote": f.quote}
```
- Inside `create_app`, after the `@app.get("/api/agents")` route:
```python
    def agent_of(key: str) -> str:
        """The project's default agent (Decision 3): seeds new pipelines; shown on home and in the sidebar."""
        return svc.store.get_setting(f"agent:{key}", "claude-code")

    @app.get("/api/projects/{key}/settings")
    def project_settings(key: str):
        project = project_path(key)
        return {"agent": agent_of(key), "linked": [_folder_json(f) for f in linked_folders(svc.store, project)]}

    @app.put("/api/projects/{key}/agent")
    def set_project_agent(key: str, body: AgentChoice):
        project_path(key)
        svc.store.set_setting(f"agent:{key}", body.agent)
        return {"agent": body.agent}

    @app.put("/api/projects/{key}/linked")
    def set_linked(key: str, body: FolderAccess):
        project = project_path(key)
        try:
            path = check_folder(project, body.path)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return _folder_json(set_access(svc.store, project, path, body.access))
```
- In `home()`, add `"agent": agent_of(p["key"]),` to each line dict, after `"git": ...`.

- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all PASS.
- [ ] **Step 5: Commit**

```bash
git add src/workbench/cli.py src/workbench/api.py tests/test_settings_api.py tests/test_cli.py
git commit -m "feat: Codex and Copilot wired in; project settings API for agent and linked folders"
```

---

### Task 7: Run view: the linked-folder Your turn card [tier: haiku]

**Files:**
- Modify:
  - `web/src/run/reducer.ts`, `web/src/run/YourTurn.tsx`, `web/src/run/Composer.tsx`, `web/src/run/RunView.tsx`, `web/src/run/run.css`;
  - `web/src/home/status.ts`, `web/src/shell/alerts.ts`.
- Test: `web/src/run/YourTurn.test.tsx`, `web/src/run/Composer.test.tsx`, `web/src/shell/useAlerts.test.tsx`

**Interfaces:**
- Consumes: Task 2's `folder` ask payload `{path, name, write, tool, source, quote}` and decisions `allow_once | always | deny`.
- Produces:
  - `AskKind` includes `"folder"`;
  - the `Folder` card;
  - `askAlert` returns `{title: "<name> needs you", sub: "Wants to read a linked folder"}` for folder asks;
  - the Composer offers only Claude Code steps.

- [ ] **Step 1: Write the failing tests**

`web/src/run/YourTurn.test.tsx`, appended:
```tsx
test("linked folder card shows the folder, where it was named, and three actions", () => {
  const onAnswer = vi.fn()
  const s = asking({ ask_id: "f1", kind: "folder", payload: { path: "../broker-frontend", name: "broker-frontend", write: false,
    tool: "Read", source: "From CLAUDE.md, line 14", quote: "The frontend lives in ../broker-frontend" } }, "implement")
  render(<YourTurn state={s} onAnswer={onAnswer} />)
  screen.getByText("Wants to read another repo")
  screen.getByText("Read only: nothing in that repo will be changed.")
  screen.getByText('From CLAUDE.md, line 14: "The frontend lives in ../broker-frontend"')
  screen.getByText('"Always allow" saves it in project settings, under Linked folders.')
  fireEvent.click(screen.getByRole("button", { name: "Always allow" }))
  expect(onAnswer).toHaveBeenCalledWith("f1", "always", undefined)
})

test("linked folder card for a write says so", () => {
  const s = asking({ ask_id: "f2", kind: "folder", payload: { path: "../fe", name: "fe", write: true, tool: "Edit", source: "Added by you", quote: null } }, "implement")
  render(<YourTurn state={s} onAnswer={() => {}} />)
  screen.getByText("Wants to change files in another repo")
  screen.getByText("Claude Code wants to change files there.")
  screen.getByRole("button", { name: "Don't allow" })
})
```

`web/src/run/Composer.test.tsx`, appended:
```tsx
test("only Claude Code steps take messages during a step", () => {
  let s = fromSnapshot(snapshot([step("review", "09", "Code review", "agent", "wait", { agent: "codex" })]))
  s = applyEvent(s, ev(1, "step_status", "review", { status: "run" }))
  render(<Composer state={s} onSend={() => {}} />)
  const box = screen.getByRole("textbox") as HTMLTextAreaElement
  expect(box.disabled).toBe(true)
  expect(box.placeholder).toBe("Codex can't take messages during a step. Ask it a follow-up when the step finishes.")
})
```
(Add `step` to that file's `./testData` import.)

`web/src/shell/useAlerts.test.tsx`: inside `test("askAlert copy", ...)`, add:
```tsx
  expect(askAlert(ask({ kind: "folder", name: "Implement", tool: "Read" }))).toEqual({ title: "Implement needs you", sub: "Wants to read a linked folder" })
```

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement**

`web/src/run/reducer.ts`:
- `export type AskKind = "permission" | "folder" | "gate" | "check_failed" | "budget"`
- In `answerText`, after the three `permission:` cases:
```ts
    case "folder:allow_once": return `Allowed once: ${p.path}`
    case "folder:always": return `Always allow ${p.path}`
    case "folder:deny": return `Don't allow ${p.path}`
```

`web/src/run/YourTurn.tsx`: add after `CopyIcon`:
```tsx
const FolderIcon = () => (
  <svg className="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M1.8 4.2c0-.6.4-1 1-1h3.4l1.5 1.6h5.5c.6 0 1 .4 1 1v6.9c0 .6-.4 1-1 1H2.8c-.6 0-1-.4-1-1z" /></svg>
)
```
After `Permission`, add:
```tsx
function Folder({ ask, step, busy, answer }: { ask: Ask; step: Step; busy: boolean; answer: Answer }) {
  const p = ask.payload, write = !!p.write
  return (
    <div className="ask">
      <h4>{write ? "Wants to change files in another repo" : "Wants to read another repo"}</h4>
      <Head step={step} kind="linked folder" />
      <div className="cmd" style={{ alignItems: "center" }}><FolderIcon />
        <code>{p.path}{p.source && <small>{p.quote ? `${p.source}: "${p.quote}"` : p.source}</small>}</code></div>
      <p>{write ? `${agentName(step.agent)} wants to change files there.` : "Read only: nothing in that repo will be changed."}</p>
      <div className="acts">
        <button type="button" className="p" disabled={busy} onClick={() => answer(ask.ask_id, "allow_once")}>Allow once</button>
        <div className="acts two">
          <button type="button" disabled={busy} onClick={() => answer(ask.ask_id, "always")}>Always allow</button>
          <button type="button" disabled={busy} onClick={() => answer(ask.ask_id, "deny")}>Don't allow</button>
        </div>
      </div>
      <p className="small">"Always allow" saves it in project settings, under Linked folders.</p>
    </div>
  )
}
```
In `YourTurn`, change the dispatch to:
```tsx
      {props.ask.kind === "permission" ? <Permission {...props} />
        : props.ask.kind === "folder" ? <Folder {...props} />
        : props.ask.kind === "gate" ? <Gate {...props} />
```

`web/src/run/run.css`, after the `.cmd .i` rule:
```css
.cmd code small { display: block; font-family: var(--font); font-size: 12px; color: var(--ink-3); white-space: normal; margin-top: 2px; }
```

`web/src/run/Composer.tsx`: replace `chatty` and the placeholder chain:
```tsx
// Codex and GitHub Copilot run as one-shot CLIs: only Claude Code takes messages during a step.
const STEERABLE = new Set(["claude-code"])
const chatty = (s: RunUI) => s.steps.filter(x => (x.status === "run" || x.status === "ask") && x.type === "agent" && STEERABLE.has(x.agent ?? ""))
```
In `Composer`, after `const on = ...`, add `const busy = state.steps.find(x => x.status === "run" && x.type === "agent")`, and before the final `: "Nothing is running right now."` insert:
```tsx
    : busy ? `${agentName(busy.agent)} can't take messages during a step. Ask it a follow-up when the step finishes.`
```

`web/src/run/RunView.tsx`: in the ask words, after the `permission` branch, insert:
```tsx
      : ask.kind === "folder" ? (ask.payload.write ? "an agent wants to change files in a linked folder" : "an agent wants to read a linked folder")
```

`web/src/home/status.ts`: add `folder: "wants to read a linked folder",` to the `what` map.

`web/src/shell/alerts.ts`: in `askAlert`, after the `permission` case:
```ts
    case "folder": return { title: `${name} needs you`, sub: "Wants to read a linked folder" }
```

- [ ] **Step 4: Run** `npm --prefix web test` and `npx --prefix web tsc --noEmit -p web`. Expected: PASS.
- [ ] **Step 5: Commit**

```bash
git add web/src/run/reducer.ts web/src/run/YourTurn.tsx web/src/run/Composer.tsx web/src/run/RunView.tsx web/src/run/run.css web/src/home/status.ts web/src/shell/alerts.ts web/src/run/YourTurn.test.tsx web/src/run/Composer.test.tsx web/src/shell/useAlerts.test.tsx
git commit -m "feat(web): linked folder Your turn card; only Claude Code steps take messages"
```

---

### Task 8: Project settings screen [tier: haiku]

**Files:**
- Create: `web/src/settings/SettingsView.tsx`, `web/src/settings/settings.css`, `web/src/settings/SettingsView.test.tsx`
- Modify: `web/src/api.ts`

**Interfaces:**
- Consumes: Task 6's routes, `getAgents`, `AGENT_LABEL`/`AgentName` (editor/model.ts) and `lineName`.
- Produces:
  - in `api.ts`: `Access`, `LinkedFolder`, `ProjectSettings`, `getProjectSettings(key)`, `setProjectAgent(key, agent)`, `setLinkedFolder(key, path, access)`, and `HomeJson` lines gain `agent: AgentName`;
  - `<SettingsView project onAgentChange? />`.

- [ ] **Step 1: Write the failing test** `web/src/settings/SettingsView.test.tsx`

```tsx
import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { SettingsView } from "./SettingsView"

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

// Copied from EditorView.test.tsx
type Reply = { status?: number; body: unknown }
function mockFetch(routes: Record<string, Reply | (() => Reply)>) {
  const calls: { method: string; url: string; body: any }[] = []
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET"
    calls.push({ method, url, body: init.body ? JSON.parse(String(init.body)) : null })
    const hit = Object.entries(routes).find(([k]) => { const [m, p] = k.split(" "); return m === method && url.includes(p) })
    if (!hit) return new Response(JSON.stringify({ error: "no route" }), { status: 404 })
    const r = typeof hit[1] === "function" ? hit[1]() : hit[1]
    return new Response(JSON.stringify(r.body), { status: r.status ?? 200 })
  }))
  return calls
}

const project = { key: "k", path: "C:/code/broker-buddy", name: "broker-buddy", line_index: 0 }
const fe = { path: "C:/code/broker-frontend", shown: "../broker-frontend", name: "broker-frontend", access: "ask",
  source: "From CLAUDE.md, line 14", quote: "The frontend lives in ../broker-frontend" }
const AGENTS = [
  { name: "claude-code", label: "Claude Code", available: true, reason: "C:/bin/claude.exe" },
  { name: "codex", label: "Codex", available: false, reason: "codex was not found on PATH" },
  { name: "github-copilot", label: "GitHub Copilot", available: true, reason: "C:/bin/copilot.cmd" },
]

test("agents with installed check; picking one saves it; a folder's access is set", async () => {
  const calls = mockFetch({
    "GET /api/agents": { body: AGENTS },
    "GET /settings": { body: { agent: "claude-code", linked: [fe] } },
    "PUT /agent": { body: { agent: "codex" } },
    "PUT /linked": { body: { ...fe, access: "read" } },
  })
  const onAgentChange = vi.fn()
  render(<SettingsView project={project} onAgentChange={onAgentChange} />)
  const codex = await screen.findByRole("radio", { name: /Codex/ })
  await screen.findByText("Not found on PATH")
  expect(screen.getAllByText("Found on this machine")).toHaveLength(2)
  await waitFor(() => expect(screen.getByRole("radio", { name: /Claude Code/ }).getAttribute("aria-checked")).toBe("true"))
  fireEvent.click(codex)
  await waitFor(() => expect(onAgentChange).toHaveBeenCalledWith("codex"))
  expect(codex.getAttribute("aria-checked")).toBe("true")
  expect(calls.find(c => c.method === "PUT" && c.url.endsWith("/agent"))!.body).toEqual({ agent: "codex" })
  screen.getByText('From CLAUDE.md, line 14: "The frontend lives in ../broker-frontend"')
  const sel = screen.getByLabelText("Access for ../broker-frontend") as HTMLSelectElement
  expect([...sel.options].map(o => o.text)).toEqual(["Ask each time", "Always allow, read only", "Always allow, read and write", "Never allow"])
  fireEvent.change(sel, { target: { value: "read" } })
  await waitFor(() => expect((screen.getByLabelText("Access for ../broker-frontend") as HTMLSelectElement).value).toBe("read"))
  expect(calls.find(c => c.url.endsWith("/linked"))!.body).toEqual({ path: fe.path, access: "read" })
})

test("adding a folder shows the server's refusal, then adds it", async () => {
  let n = 0
  mockFetch({
    "GET /api/agents": { body: [] },
    "GET /settings": { body: { agent: "claude-code", linked: [] } },
    "PUT /linked": () => (++n === 1 ? { status: 400, body: { error: "Folder not found: ../nope" } }
      : { body: { path: "C:/code/contracts", shown: "../contracts", name: "contracts", access: "ask", source: "Added by you", quote: null } }),
  })
  render(<SettingsView project={project} />)
  await screen.findByText("No linked folders yet.")
  fireEvent.click(screen.getByRole("button", { name: "Add a folder…" }))
  fireEvent.change(screen.getByLabelText("Folder path"), { target: { value: "../nope" } })
  fireEvent.click(screen.getByRole("button", { name: "Add" }))
  expect((await screen.findByRole("alert")).textContent).toBe("Folder not found: ../nope")
  fireEvent.change(screen.getByLabelText("Folder path"), { target: { value: "../contracts" } })
  fireEvent.click(screen.getByRole("button", { name: "Add" }))
  await screen.findByText("../contracts")
  screen.getByText("Added by you")
  expect(screen.queryByLabelText("Folder path")).toBeNull()
})
```

- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL (cannot resolve `./SettingsView`).

- [ ] **Step 3: Implement**

`web/src/api.ts`: add `import type { AgentName } from "./editor/model"`. Add `agent: AgentName` to the `HomeJson` line type, after `git: boolean`. Then append:
```ts
// Project settings (D12, D13): the default agent and linked folders, saved on this machine.
export type Access = "ask" | "read" | "rw" | "never"
export type LinkedFolder = { path: string; shown: string; name: string; access: Access; source: string; quote: string | null }
export type ProjectSettings = { agent: AgentName; linked: LinkedFolder[] }
export const getProjectSettings = (key: string) => api<ProjectSettings>(`${pk(key)}/settings`)
export const setProjectAgent = (key: string, agent: AgentName) =>
  api<{ agent: AgentName }>(`${pk(key)}/agent`, { method: "PUT", body: JSON.stringify({ agent }) })
export const setLinkedFolder = (key: string, path: string, access: Access) =>
  api<LinkedFolder>(`${pk(key)}/linked`, { method: "PUT", body: JSON.stringify({ path, access }) })
```

`web/src/settings/SettingsView.tsx`:
```tsx
// Project settings: the prototype's data-v="st" view and renderSettings(), minus the alerts card (the sidebar foot has mute).
import { useEffect, useState, type FormEvent } from "react"
import { getAgents, getProjectSettings, setLinkedFolder, setProjectAgent, type Access, type LinkedFolder, type Project } from "../api"
import type { AgentInfo } from "../editor/Inspector"
import { AGENT_LABEL, type AgentName } from "../editor/model"
import { lineName } from "../shell/Shell"
import "../run/run.css"
import "../home/home.css"
import "./settings.css"

const DETAIL: Record<AgentName, string> = {
  "claude-code": "Reads CLAUDE.md, skills, hooks and MCP servers",
  codex: "Reads AGENTS.md and the Codex config",
  "github-copilot": "Reads the Copilot instructions file",
}
export const ACCESS: [Access, string][] = [
  ["ask", "Ask each time"], ["read", "Always allow, read only"], ["rw", "Always allow, read and write"], ["never", "Never allow"],
]

const FolderIcon = () => (
  <svg className="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M1.8 4.2c0-.6.4-1 1-1h3.4l1.5 1.6h5.5c.6 0 1 .4 1 1v6.9c0 .6-.4 1-1 1H2.8c-.6 0-1-.4-1-1z" /></svg>
)
const msg = (e: any) => String(e?.message ?? e)

type Props = { project: Project; onAgentChange?: (agent: AgentName) => void }

export function SettingsView({ project, onAgentChange }: Props) {
  const [agents, setAgents] = useState<AgentInfo[]>([])
  const [agent, setAgent] = useState<AgentName | null>(null)
  const [linked, setLinked] = useState<LinkedFolder[]>([])
  const [adding, setAdding] = useState<string | null>(null) // the Add a folder input; null = closed
  const [error, setError] = useState("")
  const key = project.key

  useEffect(() => {
    getAgents().then(setAgents, () => {})
    getProjectSettings(key).then(s => { setAgent(s.agent); setLinked(s.linked) }, e => setError(msg(e)))
  }, [key])

  const pick = (a: AgentName) => {
    if (a === agent) return
    const was = agent
    setAgent(a); setError("")
    setProjectAgent(key, a).then(() => onAgentChange?.(a), e => { setAgent(was); setError(msg(e)) })
  }
  const setAccess = (f: LinkedFolder, access: Access) => {
    setError("")
    setLinkedFolder(key, f.path, access).then(n => setLinked(ls => ls.map(x => (x.path === f.path ? n : x))), e => setError(msg(e)))
  }
  const add = (e: FormEvent) => {
    e.preventDefault()
    const path = (adding ?? "").trim()
    if (!path) return
    setError("")
    setLinkedFolder(key, path, "ask").then(n => { setLinked(ls => [...ls.filter(x => x.path !== n.path), n]); setAdding(null) },
      err => setError(msg(err)))
  }

  return (
    <div className="view st" data-line={lineName(project.line_index)}>
      <header className="head">
        <div className="crumbs">{project.name} <span>/</span> <b>Project settings</b></div>
        <div className="title"><h2>Project settings</h2><span className="key">{project.path}</span></div>
      </header>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="stbody">
        <section className="scard" aria-labelledby="st-agent">
          <h3 id="st-agent">Agent</h3>
          <p>The agent that runs this project's steps by default. A single step can use a different one in the pipeline editor. Pipelines are saved in the default agent's folder.</p>
          <div className="agents" role="radiogroup" aria-labelledby="st-agent">
            {(Object.keys(AGENT_LABEL) as AgentName[]).map(a => {
              const info = agents.find(x => x.name === a)
              return (
                <button key={a} type="button" role="radio" aria-checked={agent === a} className="agent" onClick={() => pick(a)}>
                  <i className="radio" aria-hidden="true" /><b>{AGENT_LABEL[a]}</b><span className="det">{DETAIL[a]}</span>
                  {info && <span className={"ok" + (info.available ? "" : " no")} title={info.available ? info.reason : undefined}>
                    <i />{info.available ? "Found on this machine" : "Not found on PATH"}</span>}
                </button>
              )
            })}
          </div>
          <p className="small">Codex and GitHub Copilot don't stop to ask. Codex works in its sandbox: it changes only this folder and folders you allow to change. Copilot may read and write files but not run commands. Neither can take messages during a step.</p>
        </section>
        <section className="scard" aria-labelledby="st-links">
          <h3 id="st-links">Linked folders</h3>
          <p>Other repos the agents may look at, such as the frontend for this backend. Found in this project's CLAUDE.md, or added by you. Each folder is asked about the first time an agent needs it, unless you allow it here.</p>
          <div className="links">
            {linked.map(f => (
              <div key={f.path} className="link">
                <span className="ic"><FolderIcon /></span>
                <div><b>{f.shown}</b><small>{f.quote ? `${f.source}: "${f.quote}"` : f.source}</small></div>
                <select aria-label={`Access for ${f.shown}`} value={f.access} onChange={e => setAccess(f, e.target.value as Access)}>
                  {ACCESS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
              </div>
            ))}
            {!linked.length && <p className="small">No linked folders yet.</p>}
            {adding === null
              ? <button type="button" className="add" onClick={() => setAdding("")}><FolderIcon />Add a folder…</button>
              : <form className="addf" onSubmit={add}>
                  <input className="mono" aria-label="Folder path" autoFocus value={adding} onChange={e => setAdding(e.target.value)} placeholder="../broker-contracts" />
                  <button className="gbtn p" type="submit" disabled={!adding.trim()}>Add</button>
                  <button className="gbtn" type="button" onClick={() => setAdding(null)}>Cancel</button>
                </form>}
          </div>
          <p className="small" style={{ marginTop: 12 }}>Claude Code gets allowed folders as extra working directories (<code>--add-dir</code>) and asks the first time it reaches into a folder set to ask. Codex and GitHub Copilot can't ask during a step, so they only get folders you always allow. "Always allow" is saved on this machine, in Workbench's own settings.</p>
        </section>
      </div>
    </div>
  )
}
```

`web/src/settings/settings.css`:
```css
/* Ported from the prototype's settings view (.stbody .agents .agent .links .link .add), on the app's tokens. */
.stbody { overflow: auto; display: grid; gap: 14px; align-content: start; min-height: 0; padding-right: 2px; }
.agents { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 12px; }
.agent { position: relative; text-align: left; border: 1.5px solid var(--rule-2); border-radius: var(--r-lg); background: var(--panel); color: var(--ink); font: inherit; padding: 14px 16px; cursor: pointer; display: grid; gap: 4px; transition: border-color .2s var(--ease), background .2s var(--ease); }
.agent:hover { border-color: var(--ink-3); }
.agent[aria-checked="true"] { border-color: var(--line); background: var(--line-tint); }
.agent b { font-size: 15px; padding-right: 26px; }
.agent .det { font-size: 12.5px; color: var(--ink-3); }
.agent .ok { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--line-green-text); font-weight: 600; }
.agent .ok i { width: 7px; height: 7px; border-radius: 50%; background: var(--line-green); }
.agent .ok.no { color: var(--ink-3); }
.agent .ok.no i { background: var(--rule-2); }
.agent .radio { position: absolute; right: 14px; top: 14px; width: 18px; height: 18px; border-radius: 50%; border: 2px solid var(--rule-2); }
.agent[aria-checked="true"] .radio { border: 5px solid var(--line); }
.links { display: grid; gap: 8px; }
.link { display: grid; grid-template-columns: 28px 1fr 210px; gap: 14px; align-items: center; padding: 12px 14px; border-radius: 12px; background: var(--sunk); }
.link .ic { width: 28px; height: 28px; border-radius: var(--r-sm); background: var(--panel); display: grid; place-items: center; color: var(--ink-3); }
.link b { font-family: var(--mono); font-size: 13px; font-weight: 500; overflow-wrap: anywhere; }
.link small { display: block; color: var(--ink-3); font-size: 12.5px; }
.link select { height: 34px; border: 1px solid var(--rule-2); border-radius: 9px; background: var(--panel); color: var(--ink); padding: 0 10px; font-size: 13.5px; }
.st .add { justify-self: start; margin-top: 4px; height: 30px; display: inline-flex; align-items: center; gap: 7px; padding: 0 11px; border-radius: 9px; border: 1px dashed var(--rule-2); background: var(--panel); color: var(--ink); font: inherit; font-size: 13px; font-weight: 500; cursor: pointer; transition: border-color .15s var(--ease), background .15s var(--ease); }
.st .add:hover { border-color: var(--line); background: var(--line-tint); }
.addf { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.addf input { height: 34px; flex: 1 1 220px; border: 1px solid var(--rule-2); border-radius: var(--r-md); background: var(--panel); color: var(--ink); padding: 0 11px; font-size: 13px; }
@container (max-width: 760px) { .agents { grid-template-columns: 1fr; } }
@container (max-width: 480px) { .link { grid-template-columns: 28px 1fr; } .link select { grid-column: 1 / -1; } }
```

- [ ] **Step 4: Run** `npm --prefix web test` and `npx --prefix web tsc --noEmit -p web`. Expected: PASS. If `tsc` flags `HomeJson.agent` missing in a home test fixture, add `agent: "claude-code"` to that fixture's lines.
- [ ] **Step 5: Commit**

```bash
git add web/src/api.ts web/src/settings
git commit -m "feat(web): project settings screen: agent with installed check, linked folders with access levels"
```

---

### Task 9: Wire settings into the app, home, sidebar and editor [tier: sonnet]

**Files:**
- Modify:
  - `web/src/App.tsx`, `web/src/shell/Shell.tsx`;
  - `web/src/home/HomeView.tsx`, `web/src/home/ProjectPage.tsx`;
  - `web/src/editor/model.ts`, `web/src/editor/EditorView.tsx`, `web/src/editor/Inspector.tsx`.
- Test: `web/src/shell/Shell.test.tsx`, `web/src/editor/Inspector.test.tsx`, `web/src/editor/EditorView.test.tsx`, `web/src/home/ProjectPage.test.tsx`

**Interfaces:**
- Consumes: Task 8's `SettingsView`, `getProjectSettings` and `HomeJson` line `agent`; Task 6's routes.
- Produces:
  - `type Page = "home" | "run" | "hist" | "proj" | "st"` in App.
  - `ShellFoot({ conn, agents, agent? })`. `agent` is the current project's default and defaults to `"claude-code"`.
  - `blankModel(agent: AgentName = "claude-code")`.
  - `EditorView` gains the prop `defaultAgent?: AgentName`.
  - `Inspector` gains the prop `linked?: string[]` (linked folder names, default `[]`).

Rules:
- **App routing.**
  - `go()` maps `p.view === "st"` to page `"st"`. `showSt = page === "st" && project` renders `<SettingsView key={showSt.key} project={showSt} onAgentChange={() => refresh()} />`, before the `showProj` branch.
  - `current.view` is `"st"` when `showSt`, so the sidebar's "Project settings" item shows as current.
  - Pass `agent={home?.lines.find(l => l.key === selected)?.agent}` to `ShellFoot`.
  - Pass `defaultAgent={home?.lines.find(l => l.key === editProject.key)?.agent}` to `EditorView`.
- **ShellFoot.**
  - Find the agent by `agent ?? "claude-code"`. The text becomes `` `${a.label} connected` `` or `` `${label} not found` ``, with the label from `AGENT_LABEL` when `a` is missing.
  - The dot's `off` class follows that agent.
  - "Claude Code connected" stays the copy for the default.
- **Home tag:** `agentName(l.agent ?? pipe?.agent ?? "claude-code")` (Decision 3: the project's agent).
- **ProjectPage:** for a missing non-Claude agent, the text becomes `` `${a.label} not found. Install it, then start the run again.` `` The Claude Code text is unchanged.
- **Editor.**
  - `load()` uses `blankModel(defaultAgent)` for a new pipeline, so it saves into that agent's folder (D7, D12).
  - `EditorView` fetches `getProjectSettings(projectKey)` once and passes `linked={s.linked.map(f => f.name)}` to `Inspector`; on error it passes `[]`.
  - Inspector: an agent option for an unavailable agent reads `" (not installed)"` instead of `" (not set up yet)"` (prototype copy). For an agent step with `linked.length > 0`, it shows, below Instructions:
```tsx
          <label className="check"><input type="checkbox" checked={n.linkedFolders.length > 0}
            onChange={(e) => set({ linkedFolders: e.target.checked ? linked : [] })} />
            <span>May use linked folders<small>{linked.join(", ")}. Each folder's access is set in project settings.</small></span></label>
```

- [ ] **Step 1: Write the failing tests**
  - `Shell.test.tsx`: `render(<ShellFoot conn="live" agents={[{ name: "codex", label: "Codex", available: true, reason: "" }]} agent="codex" />)`, then expect the status text "Codex connected". Rendering it with `agents={[]}` and `agent="github-copilot"` gives "GitHub Copilot not found".
  - `Inspector.test.tsx`: render with `model={blankModel()}`, `selectedKey="n1"`, `agents={[{ name: "codex", label: "Codex", available: false, reason: "" }]}`, `linked={["broker-frontend"]}` and an `onChange` spy.
    - Clicking "May use linked folders" calls `onChange` with a model whose `nodes[0].linkedFolders` equals `["broker-frontend"]`.
    - The agent select has the option text "Codex (not installed)".
    - With `linked={[]}` the checkbox is absent.
  - `EditorView.test.tsx`: with `file={null}` and `defaultAgent="codex"` (and `GET /settings` mocked to `{agent: "codex", linked: []}`), the YAML pane shows `agent: codex` and the save target reads `.codex/pipelines/`. Use the file's existing `mockFetch` and the queries its other new-pipeline tests use.
  - `ProjectPage.test.tsx`: a pipeline whose step agent is `codex`, with Codex unavailable, shows "Codex not found. Install it, then start the run again." and Start run is disabled.
- [ ] **Step 2: Run** `npm --prefix web test`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** the rules above.
- [ ] **Step 4: Run** `npm --prefix web test`, `npx --prefix web tsc --noEmit -p web` and `npm --prefix web run build`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): project settings page, project agent in sidebar and home, editor seeds new pipelines with it`

---

### Task 10: End-to-end check and README [tier: sonnet]

**Files:**
- Modify: `README.md`, adding an "Agents and linked folders" section. Keep it to 12 lines or fewer, and say:
  - where pipelines live per agent;
  - that Codex and Copilot must be installed and logged in with their own CLIs (Workbench never handles their credentials);
  - what each one is allowed to do (Decision 1);
  - how linked folders and their access levels work;
  - that settings are saved in `~/.workbench`.

- [ ] **Step 1: Run** `uv run pytest -q`, `npm --prefix web test`, `npx --prefix web tsc --noEmit -p web` and `npm --prefix web run build`. Expected: all green.
- [ ] **Step 2: Check it by eye** in the desktop app's browser pane.
  1. **Demo.**
     - Start it: `WORKBENCH_FAKE=1 uv run workbench tests/fixtures/demo-project --no-browser --port 4567`, with `npm --prefix web run dev`.
     - Start a run. At 06 Implement, the Your turn card reads "Wants to read another repo" and names `../broker-frontend` with its CLAUDE.md line. The station and pill are red, and away from the run view the toast says "Wants to read a linked folder".
     - Answer "Always allow". The run continues, and History shows "Always allow ../broker-frontend, read only".
  2. **Settings.**
     - Open Project settings from the sidebar.
     - Three agent cards show "Found on this machine" or "Not found on PATH" (in demo mode every agent is "found"). Pick Codex: the radio moves, home's tag says Codex, and the sidebar foot says "Codex connected".
     - Create a pipeline: it saves under `.codex/pipelines/`. Delete that file afterwards.
     - Add a folder: a bad path shows "Folder not found: …", and a real sibling folder appears with "Added by you". Change its access, reload, and check that the access stuck.
  3. **Real mode without the CLIs.** Stop the demo and run `uv run workbench tests/fixtures/demo-project --no-browser --port 4568` (no `WORKBENCH_FAKE`).
     - On a machine without `codex`/`copilot` on PATH, settings shows "Not found on PATH" for them.
     - A pipeline whose step uses `agent: codex` can't start: the project page says "Codex not found. Install it, then start the run again."
     - Do not log in to anything: this check needs no credentials.
  4. **Phone.** `resize_window` to 390 × 844, in light and dark: the settings page doesn't scroll sideways, the agent cards stack, and each link row puts its select under the path. Reset to desktop.

  Restore the fixture (`git checkout -- tests/fixtures/demo-project`), and stop every server you started.
- [ ] **Step 3: Run** the Step 1 commands again. Expected: green.
- [ ] **Step 4: Commit** `docs: agents and linked folders in the README`

---

### Task 11: Whole-branch review [tier: opus]

- [ ] **Step 1:** Use superpowers:requesting-code-review on `main..feat/agents-settings`, with this plan, the spec (D12, D13, Q3, §5) and the Review Focus list as the brief. Ask the reviewer to check in particular:
  - **Claude provider:** the hook and `can_use_tool` paths for every access level and for `blocked_path`.
  - **CLI providers:**
    - no prompt text reaches a command line;
    - the process tree dies on Stop and on server shutdown (`Runner.close` cancels the task, so `_run` kills the CLI);
    - nothing reads or forwards credentials.
  - **Project writes:** nothing new is written into a project.
  - **Copy and red:** the copy matches the Global Constraints, and red appears only for Your turn.
- [ ] **Step 2:** Fix what the review finds, with tests, and commit each fix. Re-run `uv run pytest -q`, `npm --prefix web test` and `npx --prefix web tsc --noEmit -p web`.
- [ ] **Step 3:** Use superpowers:finishing-a-development-branch to offer merging `feat/agents-settings` into `main`. Do not merge without the user's go-ahead.

---

## Later plans

- Codex and Copilot permission cards over ACP or `codex app-server` (Decision 1c).
- Packaging: the single `.exe`.
