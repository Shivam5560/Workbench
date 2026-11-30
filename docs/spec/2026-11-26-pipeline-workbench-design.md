# Pipeline workbench: brainstorm record (draft)

- **Status:** brainstorm in progress, not approved. Nothing is built yet.
- **Date:** 2026-11-26
- **Working name:** "pipeline workbench". This is a placeholder; no name has been chosen.
- **Home:** this file sits in broker-buddy only until the tool's own repo exists. Then it moves there (decision D6).
- **Next:** answer the open questions (§7), then a UI design pass (§8), then an implementation plan.

---

## 1. Why this exists

`pipe-ui.exe` was built for one project. It runs a single, fixed delivery pipeline (Jira → spec → code → MR) for a Java/OpenSpec codebase. Its UI is judged very poor.

The team wants a generic tool that each developer installs on their own machine:

- start it from any terminal;
- open several project folders side by side;
- build and run free-form agent pipelines per project, from the UI;
- own and maintain the tool themselves.

---

## 2. What pipe-ui.exe is (recon, 2026-11-26)

### Method and safety

- The bundled script was extracted from the `.exe` without running it.
- Secret-like values were redacted at extraction time, before anything was read. Four values matched the patterns for passwords, tokens, connection URLs and keys; none of them was ever viewed.
- Extractor: scratchpad `tools/extract_sea.py`.
- Redacted source: scratchpad `pipe-ui-src/pipe-ui.cjs`. The scratchpad is temporary, so re-extract if it is needed later.

### Packaging

| Item | Finding |
|---|---|
| Binary | Node.js 24.13.1 Single Executable Application (SEA): `node.exe` plus an injected blob, 100,990,976 bytes in total. |
| Script | `pipe-ui.cjs`: 7,209,076 bytes, about 187k lines. It starts at byte offset 91,532,027, with its 8-byte little-endian length just before that offset. |
| Source path | Built from `…\varia\pipeline\graph\dist\pipe-ui.cjs` on a CHESSGV machine. |
| Config | `config/pipeline.json` is embedded as an SEA asset and read through `sea.getAsset`. A per-machine local override is merged over it. |
| Git | Untracked in broker-buddy. Created 2026-11-25. Nothing in the repo references it. |

### Stack bundled

- **Workflow and agents:** `@langchain/langgraph` and `@langchain/core` (LangGraph.js), `@modelcontextprotocol/sdk`, `zod`, `ajv`.
- **Reports:** `exceljs`, `pdf-lib`, `archiver`.

### Own modules

**Driver (`../src`):**

- **Core:** engine, gates, runner, state, config, credentials, sessions, models, prompts, usage, git, split, publish, archive, intake, metrics, report, java, database, docreview, fetch, links, scope, seal.
- **Checks (`checks/`):** headers, skills, scenarios, testcases, tools, reqmap, diffscan, integrity, junit-structure, impact, codereview.

**UI server (`src`):** driver, graph, runs, login, hub, readmodel, folders, server, report-view, report-xlsx, report-pdf, report-run.

**Entry point:** `bin/pipe-ui.mjs`.

### How it works

- **Graph** (`src/graph.mjs`):
  - one LangGraph `StateGraph` with a `route` node;
  - human nodes: doc_review, spec_review, code_review, manual_test, mr, split_review, archive, spec_branch, pause;
  - agent nodes: fetch, doc-review, author, impact, revise_spec, implement, tests, junit, review, impact-post, revise_code, split, ask;
  - action nodes: approve_*, waive_junit, rework, build_mr, build_split, build_spec, do_archive.
- **Fixed order:** `whereNext()` hardcodes the sequence:
  1. fetch
  2. doc review (gate **G0**)
  3. spec writing and impact (gate **G1**)
  4. implement and tests (can run in parallel)
  5. junit
  6. review
  7. manual test
  8. code sign-off (gate **G3**)
  9. MR or split branches (gate **G4**)
  10. OpenSpec archive

  Spec or code rework sends the flow back to an earlier step.
- **Gates:** each gate is a LangGraph `interrupt()` carrying an action list. The UI answers with a `decision`, and nodes return `Command({goto})`.
- **Agent calls:** stages spawn `claude -p --output-format json`, or `stream-json` in debug mode. The protocol is `claude` or `plain`, with permission prefixes (bashAllow, bashDeny, gitRead), env keep/drop rules, `--max-budget-usd`, and orphan-process recovery.
- **Persistence:**
  - checkpointer is `MemorySaver`, which is in memory only and lost on restart;
  - the record of truth is files per change: `run-record.json`, `audit.jsonl` and `usage.jsonl`;
  - interrupted stages are marked failed on the next start.
- **Folder picker:** lists drives and directories, and only accepts folders that contain `.git` (`isRepoDir`).

### Why it is single-project

1. The pipeline order is code (`whereNext`), not data. Users can't define their own.
2. It assumes a specific stack: Java, JUnit and Liquibase scope globs; OpenSpec changes and archive; Jira intake; git categories and commit order.
3. It requires `.git`, and handles one repo per run.
4. Its UI is judged poor and the team doesn't control its source.

---

## 3. Market scan (web, 2026-11-26)

| Tool | Fit | Gaps for us |
|---|---|---|
| [Archon](https://github.com/coleam00/archon) (MIT, TS/Bun) | Closest match. YAML DAG workflows in `.archon/workflows/` with agent, bash, loop, approval-gate and child-workflow nodes, plus `when` conditions. Web console (`archon serve`); the drag-and-drop builder is experimental. Providers: Claude Code, Codex, Pi (pluggable). SQLite or Postgres run log with cost. Windows installer. | Built around git worktrees, so non-git folders are unclear. No documented default workflow per project. Telemetry is on by default. Someone else's UI and design. |
| [Paradev / Superset](https://superset.sh/), [Orchestrator.inc](https://orchestrator.inc/), [Vibe Kanban](https://www.vibekanban.com/), Claude Squad, Emdash, T3 Code, Conductor | Run many agents in parallel across repos. | No user-defined pipelines or gates. Paradev has no Windows build. Conductor is Mac-only and closed source. |
| [agents-ui](https://github.com/Ngxba/claude-code-cli-ui), [Agentrooms](https://claudecode.run/), CloudCLI | Web UIs over Claude Code. | Thin on pipelines, gates and resume. |
| LangGraph (Py/JS) | Graphs built at runtime, `interrupt`/`Command` gates, SQLite and Postgres checkpointers. Already used by pipe-ui. | It is a library; the UI and app are ours to build. |
| Mastra / Inngest AgentKit / Temporal | TypeScript agent framework, or durable runtimes. | No gain over LangGraph here. Temporal is for crash-proof runs lasting days, which is overkill for us. |
| [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) (Py/TS) | Drives Claude Code from code: message stream, hooks, a `canUseTool` permission callback, MCP, sessions, `total_cost_usd`. Loads project `.claude` settings when told to. | Single agent sessions only, not a workflow engine. It will be the Claude provider inside our engine. |

Roundups used:

- [Augment: 9 open-source orchestrators](https://www.augmentcode.com/tools/open-source-agent-orchestrators)
- [defract 2026](https://defract.dev/blog/best-claude-code-orchestrators-2026)
- [Nimbalyst GUI comparison](https://nimbalyst.com/blog/best-claude-code-gui-tools-2026/) (vendor-written)
- [Arize orchestration tools](https://arize.com/resources/best-agent-orchestration-tools/)
- [Cadenya LangGraph.js HITL](https://cadenya.com/other-content/langgraph-js-human-in-the-loop)
- [Claude Code headless docs](https://code.claude.com/docs/en/headless)

---

## 4. Decisions made (by the user unless marked "my call")

| # | Decision | Why |
|---|---|---|
| D1 | **Build our own**, not adopt or fork Archon. | The team must own and maintain the UI. |
| D2 | **Users:** the team, each on their own machine. No shared server, no sign-in. | Local tool. |
| D3 | **Launch:** a command on PATH starts a local server and opens a browser tab (pipe-ui style). It is generic, not tied to any one project. | Simplest form to maintain. |
| D4 | **Backend:** Python + FastAPI + LangGraph (Python). **UI:** TypeScript/React. | Matches the team's ai-service skills; LangGraph Python is the reference implementation. |
| D5 | **Design first:** the UI is designed with the `impeccable` and `taste-skill` skills before any code. | pipe-ui's UI is "very bad". |
| D6 | **New separate repo** for the tool. | It is generic, not part of ai-service. |
| D7 | **Workflow storage** is in the project, under the selected provider's folder. Claude Code → `<project>/.claude/pipelines/*.yaml`; a future Codex provider → `.codex/pipelines/`. | Shared with the team through the repo; plain files, so no `.git` is needed. |
| D7a | *(my call)* Don't use `.claude/workflows/`. | Claude Code's own Workflow feature reads saved scripts from that path. |
| D7b | *(my call)* Create `.claude/pipelines/` on first save if it is missing. | `.claude` is optional in a project. |

---

## 5. Requirements

### Projects

- Open any folder. `.git` and `.claude` are both optional.
- Several projects are open at once (tabs or a sidebar).
- Reopening a folder lists its previous runs. From there you can resume a paused or failed run, view finished ones, or start a new run.

### Workflows (pipelines)

- Each project can have many pipelines. One is the **default**, and a dropdown picks another for a run.
- Pipelines are **created and edited in the UI**, on a visual graph canvas. The YAML file is the saved form.
- **Free-form:** any steps, any order, branches, back-edges (rework loops) and gates. Nothing like pipe-ui's hardcoded `whereNext`.
- pipe-ui's Jira → spec → code → MR flow becomes one example pipeline, not the product.

### Agent provider

- Each agent step names a provider. Only **Claude Code** is supported for now; the interface allows adding others later.
- Claude steps run inside the project folder. They honour that project's `CLAUDE.md`, `.claude/rules`, skills, plugins, hooks, MCP servers and settings, exactly like a normal Claude Code session there.
- The UI lists the available skills, slash commands and plugins so a step can pick one. *(my guess, to confirm)*

### Run metadata

- **Kept per run:** status per step, gate decisions (who, when, note), cost and tokens, outputs and artifacts, and an audit trail.
- **Storage stays small by design (§6).**

### Security

- Never read or log secrets or DB credentials: no `.env*` reads, and redaction in logs.
- An agent never runs a tool unseen. See question Q3.

---

## 6. Storage design: answer to "won't checkpoints grow?"

- **Checkpoint state holds pointers, not content:** ids, statuses, decisions and file paths. That is a few KB per step, so a 50-step run is about 0.5 MB or less. *(estimate, not measured)*
- **Big content is written once as files** (gzip), outside the checkpoints, and linked from the state. This covers Claude transcripts, agent output and reports, and can be MBs per step.
- **Checkpointer:** the LangGraph SQLite saver, in an app-home DB, so runs survive restarts. pipe-ui's `MemorySaver` loses them.
- **Retention:**
  - when a run finishes, keep only its latest checkpoint plus the append-only audit log;
  - purge transcripts after N days (configurable);
  - a "storage used" figure is shown per project.
- **Trap to avoid:** pipe-ui's `events` state field is concat-appended. If it were checkpointed to disk every step, each checkpoint would repeat the whole history. Events go to the audit log instead.

---

## 7. Open questions (to ask next)

| # | Question | My recommendation | Alternatives |
|---|---|---|---|
| Q1 | Step types for v1 | Agent step (prompt, skill or slash command) and human gate (approve / reject / send back with note / pick route). | Shell or check step (a command's pass/fail picks the branch). Loop, parallel and sub-pipeline (more editor work). |
| Q2 | Two runs in the same folder | One active run per folder; others queue. Different projects still run in parallel. Works without git. | A git worktree per run when `.git` exists (merge-back work). No guard (agents overwrite each other). |
| Q3 | Claude wants a tool the project doesn't pre-allow | Ask in the UI: the step pauses and shows an Allow/Deny card (Agent SDK `canUseTool`). | A per-step allowlist that auto-denies anything else (good for unattended runs). Project settings only (steps can stall silently). |
| Q4 | Where run data lives | App home (`~/.<app>/`): SQLite plus a transcripts folder, keyed by project path. Nothing written into the repo. | `<project>/.claude/pipelines/.runs/`, git-ignored. |
| Q5 | Packaging | Python backend frozen with PyInstaller into one `.exe`, with the built React UI bundled as static files. | `pipx install` (needs Python on each machine). |
| Q6 | Integrations in v1 | None built in. Jira, GitLab and similar come in through the project's MCP servers, which Claude steps already see. | Native Jira intake like pipe-ui. |
| Q7 | Tool name | none yet | |

---

## 8. Next steps

1. Answer Q1–Q7. Update this file with the answers.
2. **UI design pass** (D5): the `impeccable` skill plus `taste-skill:design-taste-frontend` in app-screens mode. Screens:
   - project switcher and home;
   - project page (pipelines, default, run history);
   - pipeline canvas editor;
   - live run view (steps, transcript stream, gate card, permission card);
   - run history and audit.

   Output: mockups for the team to review, plus a DESIGN.md.
3. Builder-check review of the finished design document. Then the user approves it.
4. Implementation plan (`superpowers:writing-plans`) in the new repo.

### Look-and-feel options (2026-11-26, awaiting team choice)

- Page: [design/look-and-feel-options.html](design/look-and-feel-options.html), also published as an artifact. Product facts behind it: [PRODUCT.md](PRODUCT.md).
- Each direction is shown as the live run view, with a simulated run, working permission and gate cards, and light and dark themes:
  - **A · Strip board** (assigned by the impeccable roll): steps are flight strips in a rack; the step that needs you slides out of the rack.
  - **B · Line map** (a challenger that beat A on both tests): the pipeline is a metro line diagram; gates are interchanges; the rework loop is a dashed branch line.
  - **C · Ticket rail** (from my own list): every active run across all projects hangs on one kitchen-pass rail; steps are line items on the ticket.
- Fallback: the category standard (a Linear- or Vercel-style neutral app) is always available if the team prefers it.
- Seed reference: `seed:dfd3294125626a4e`.
- **Chosen (2026-11-26): B · Line map**, made friendlier and with chat. Page: [design/line-map.html](design/line-map.html). Direction contract: `.impeccable/surfaces/design-line-map-html.md`.
  - D8: softer look and plain-language copy. Rounder panels, a softer line colour, coral for "needs you", status in words ("Claude is writing tests").
  - D9: the user can message Claude during a run. The message goes to the running step's session (Agent SDK streaming input) and Claude reads it at its next turn; with parallel steps, the user picks which step, the first by default. Messages are kept in the audit trail. The composer is off while a gate waits or after the run ends. Open question: whether a message that arrives during a long tool call waits or interrupts. The mock assumes it waits.
  - Sending work back at a gate takes an optional note, which goes to the rework step.
- D10: **Revisit any step.** Clicking a station opens a step drawer with tabs for transcript, files changed (with a diff preview) and instructions. A running step streams live; a finished one can be replayed. A finished step can also be asked follow-ups: this resumes its agent session and does not change the run. Follow-ups are kept in the audit log. Gates show the decision, who made it, and where sending back goes.
- D11: **Pipeline editor.** Build the pipeline on the line map: add agent steps, gates, checks and actions; insert between stations with +; mark a station to run in parallel with the one before; choose where a gate sends work back. The YAML is written live beside the map, with the selected station's lines highlighted. Save writes `<agent dir>/pipelines/<name>.yaml`. Editing the YAML directly is not in the prototype yet.
- D12: **Agent per project, override per step.** The project picks Claude Code, Codex or GitHub Copilot, with an installed check. Any agent step can override it (in the sample, Code review runs on Codex). This generalises Q3's provider interface. Pipelines go in the default agent's folder: `.claude/`, `.codex/`, or `.github/pipelines/`. The `.github/` path for Copilot is my assumption.
- D13: **Linked folders.** Other repos are listed in project settings, either suggested from paths named in CLAUDE.md (e.g. `../broker-frontend`) or added by hand. Each has an access level: ask each time, always read, read and write, or never. The first time an agent reaches into a folder set to "ask", the run shows a Your turn card (allow once, always allow, don't allow). For Claude Code, allowed folders are passed as extra working directories (`--add-dir`); "Always" is saved locally. To check during the build: the equivalent mechanism for Codex and Copilot.
- YAML keys used in the prototype: `name`, `default`, `agent`, `steps[]` with `id`, `name`, `type` (agent/gate/check/action), `agent`, `prompt`, `run`, `approver`, `on_send_back`, `linked_folders`, and `parallel:` groups. Proposal only, not yet a schema.
- D14: **All lines (home).** One row per open project, with projects that need you first and edged in red. Each row shows the line bullet, path, current or last run, a mini line map of that run, the agent, tags (git or no git, default pipeline), and a status in words. A project with no pipeline offers "Create a pipeline". Below: recent activity across all lines. The sidebar's "All lines" carries a red count while anything waits.
- D15: **History and audit.** Per project: a runs table (run, mini map, started and duration, cost, outcome) filtered by All, Not finished or Finished, with a total cost line. Selecting a run shows its audit timeline (who did what and when, including notes on gate decisions and permission answers). A failed run offers "Resume from <station>"; finished runs offer "Run again". Storage used and the transcript retention period are shown at the bottom (from §6).
- **Finish review (2026-11-26):** an independent reviewer ran two rounds. Seven of eight material fixes were resolved: red only for "your turn", toast never covers Pause and Stop, narrow layout at 1180px and below (bullet rail, Your turn first), no repeated transcript lines, non-modal step panel, no eyebrows, no clipped text or tables. Partial: fonts still load from the Google CDN in the prototype. Not verified: a 390px phone capture, and replay and resume shown in stills. Two regressions were fixed (map card scrolling both ways, rail footer label).
- **DESIGN.md** (written from the built prototype) and `.impeccable/design.json` now hold the tokens and nine named rules. Requirements carried into the build: self-host Albert Sans and JetBrains Mono; theme scrollbar arrow buttons. Open design questions: a fifth line colour and beyond; logo and brand rule once the tool has a name.
- Next: the implementation plan (`superpowers:writing-plans`) in the new repo, using DESIGN.md and this file.

### Answers to §7 (2026-11-26)

- **Q1 (step types):** agent, gate, check and action, plus parallel groups and a gate's send-back target (as built in the prototype).
- **Q2 (D16, concurrency):** one active run per *run slot*.
  - In a folder without git, the slot is the folder.
  - With git, the slot is the branch, and each run's branch gets its own git worktree, under `~/.workbench/worktrees/`. Runs on different branches of one repo therefore go in parallel, and the ticket branch becomes the MR, so nothing is merged back.
  - If the branch is already checked out in the project folder, the run uses that folder.
  - A second run on a busy slot waits in a queue.
  - Linked folders are resolved from the main project folder, not the worktree.
- **Q4 (D17, run data):** app home `~/.workbench/` (override with `WORKBENCH_HOME`). It holds one SQLite file (runs, events, LangGraph checkpoints), gzipped transcripts, and worktrees. Nothing is written into the repo except `.claude/settings.local.json` when you choose "always allow".
- **Q5 (D18, install):** `uv tool install`, a Python package with the built UI inside it. A single .exe can come later.
- **Q6:** no built-in integrations; Jira and GitLab come through the project's MCP servers.
- **Q7:** the name is still open; the placeholder is `workbench`.
- **D19 (chat to a running step):** the Agent SDK documents steering as `interrupt()`, then `query()` with the user's message, so a message stops the current tool call and the step continues with the message in context. This replaces the prototype's assumption that a message waits for the current action to finish.
- **D20 (plans):** the build is split into plans. Plan 1 is a walking skeleton: engine, Claude Code provider, storage, API and the run view. Later plans cover the editor, history and audit, the home screen, settings, other agents, linked folders and packaging polish.

### My architecture calls so far (not yet agreed)

- **Graph:** LangGraph `StateGraph` compiled at run start from the pipeline YAML.
- **Steps:** each step type is one node factory. Gates use `interrupt()` and resume with `Command(resume=…)`.
- **Claude provider:** the Python Claude Agent SDK, with `cwd` set to the project and the project's settings sources loaded.
- **Live updates:** streamed to the UI over SSE or WebSocket.
- **Canvas:** React Flow.
