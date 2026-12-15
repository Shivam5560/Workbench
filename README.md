# workbench

Local tool that runs agent pipelines (YAML) on your projects, with a web UI.

## Install

Build the web app first (`uv build` and `uv tool install` package whatever is in `src/workbench/static/`):

    npm --prefix web ci && npm --prefix web run build
    uv tool install .

Run `workbench [path-to-project]`. It opens http://127.0.0.1:9999 in your browser; a bookmark keeps working across restarts.
Options: `--port`, `--no-browser`. Only one Workbench can use a port, so close the running one or pass another port.
Update: pull, rebuild the web app, then `uv tool upgrade workbench` (or `uv tool install --force .`).
Demo mode with a fake provider (no Claude calls, no cost): `WORKBENCH_FAKE=1 workbench`.
Share it: push a version tag (`git tag v0.3.0 && git push origin v0.3.0`). The Release workflow tests, builds `workbench-<version>.zip` with that version (the wheel, `start.bat`, `start.sh` and `README.txt`) and attaches it to a GitHub Release. Running the workflow by hand builds the zip as an artifact without a release. Locally, `packaging\release.bat` (Windows) or `sh packaging/release.sh` builds the same zip. Recipients unzip it and double-click `start.bat` (or run `sh start.sh`). The first start installs whatever is missing (uv, Python 3.12, Workbench); later starts install nothing, and a newer release installs itself once.

## Where things live

- App home: `~/.workbench` (override with `WORKBENCH_HOME`): run store, settings, and `worktrees/`.
- Pipelines, per agent, inside each project: `.claude/pipelines/*.yaml` (Claude Code), `.codex/pipelines/*.yaml` (Codex), `.github/pipelines/*.yaml` (GitHub Copilot).
- **SDLC pipeline, out of the box:** requirement → spec → plan → build → code, UX and QA review → PR ([how it works](src/workbench/starter/sdlc/README.md)). On a project's page, **Add SDLC pipeline** copies it into `.claude/pipelines/`. It becomes the default pipeline unless the project already has one. It also turns on, in the project's `.claude/settings.json`, the plugins its stations use that you have installed (superpowers, ponytail, impeccable, taste-skill, ui-ux-pro-max, playwright, atlassian), and names the ones you don't have. Fix rounds re-check only what the fix changed.

## Agents and linked folders

- Pick the project's agent in Project settings. Pipelines live per agent (see above); new ones are saved under that agent's folder.
- `stage:` on a step (e.g. `Plan`, `Build`, `Verify`) groups consecutive steps into a labelled band on the run graph, with a done count. Optional; leave it out and the graph has no bands.
- `model:` on an agent or action step picks its model. The editor lists the models your own Claude Code, Codex or GitHub Copilot offers you, asked from the CLI (kept for ten minutes). If a CLI can't be asked you can type a name. A model typed in the YAML also works. Left out, the agent uses its own setting; if that setting names a model your account can't use, the step fails with the agent's message, so pick one.
- `effort:` on an agent or action step sets reasoning effort. The editor offers the levels the chosen model takes (from `none` and `minimal` up to `max` and `ultra`); some models take none. Claude Code gets `--effort`, Codex `model_reasoning_effort`, Copilot `--reasoning-effort`. Codex and Copilot follow-ups keep the step's model and effort; Claude Code follow-ups use the agent's own setting.
- Codex (`codex`) and GitHub Copilot (`copilot`) must be installed and logged in with their own CLIs. Workbench never handles their credentials.
- Codex runs with a workspace-write sandbox and no network; Copilot gets file read/write tools only: shell commands and URLs are denied. Neither can stop to ask. Claude Code steps run in auto mode: routine actions go ahead without asking (Workbench also lets through any shell command that only reads, such as grep, git log or head, even when auto mode hands it back), and you see a Your turn card only for a question, a linked folder set to ask, or an action auto mode won't take on its own. Only Claude Code steps take messages. Gates and Input stations pause the run whatever the agent.
- Linked folders are other repos a step may use (named in `linked_folders:`, suggested from CLAUDE.md). Access is ask, read only, read and write, or never. Claude Code asks before using a folder set to ask; Codex and Copilot can't ask: Codex is handed only read and write folders, Copilot is handed read and read-and-write folders and can write to either. Workbench can't fence what they read: both can read folders set to Never allow, and secret files such as `.env`. Only Claude Code is kept out of those.
- Settings, including "Always allow" answers, are saved in `~/.workbench`, never inside the project.

## What each step loads, and sessions

Every step starts an agent session, and its starting context is billed again each time. Two settings control that.

`context:` on the pipeline, or on one agent or action step to override it. Default `full`.

| `context:` | Claude Code loads | Use for |
| --- | --- | --- |
| `full` | all your settings: personal plugins, skills, hooks and MCP servers | steps that need your own MCP servers or skills |
| `project` | the project's `CLAUDE.md`, settings and MCP servers, without your claude.ai connectors. From your own settings file only permissions, `PreToolUse` hooks, sign-in, environment and model | most build steps; the same for every developer |
| `lean` | as `project`, without skills or MCP servers, with Read, Edit, Write, Bash, Grep, Glob and questions only | small edits, tests, summaries |

Codex loads the same at every level. For Copilot only `lean` differs: no built-in MCP servers, and fewer tools.

`session: continue` on a step carries on the session of the nearest earlier step run by the same agent, so it keeps what that step read and did, and its context is already cached. Without it a step starts fresh, which suits independent reviews. The history grows as steps share it. Steps in a parallel group can't continue, and a follow-up waits while a later step is using the session. Stations you add in the editor continue by default when an earlier one uses the same agent; existing and hand-written pipelines stay fresh unless they say otherwise.

Claude Code steps run with Claude Code's own system prompt, plus a short rule to read narrowly: search before reading, line ranges instead of whole files, a read-only `Explore` subagent on Haiku for surveys across files, in place of Claude Code's own, which can run on Opus (not on `lean`), and the Write tool for new files. A command may print 15,000 characters into the step (set `BASH_MAX_OUTPUT_LENGTH` to change it).

`session: handoff` starts a new session that gets only the earlier same-agent step's `## Handoff` summary. That step is asked to write one just when a later step needs it. Use it when the next step runs on a different model: a prompt cache belongs to one model, so `continue` would make the new model read the whole history again.

**Subagents.** A Claude Code step that starts background subagents (for example with a subagent-driven skill) waits for them: it ends only when none is still running and the agent's last turn is over. The station shows how many are running (`Working · 2:10 · 2 subagents`), and the feed says when each starts and ends. Background shells, such as a dev server, don't hold a step open. If the fix loop can't continue a step's earlier session, the step starts a new one with the check's output.

## Where a run works

Leave Branch blank to run in the project folder, or name another branch to get a separate worktree, which holds tracked files only. **Runs in: This folder, switched to the branch** checks the branch out in the project folder instead, so ignored files (`.venv`, `node_modules`, local indexes) are there. With uncommitted files you choose: bring them along, stash them, or commit them first (never secret files). It is refused while another run is using the folder.

Or describe the work, pick which agent decides, and press **Decide**: it suggests a branch here or a worktree, with a name and a reason, or asks you one question. It runs once in an empty folder, only fills the form, and nothing happens until you press Start run.

## Machines: run a check somewhere else

A check station can run on another computer, to verify a build on Linux, a larger box or a CI-like host.

1. Make sure `ssh <destination>` works in a terminal with your key, without a password prompt.
2. In Project settings, under Machines, add a name, the SSH destination and, if you want, a folder. Press Test.
3. In the pipeline editor, pick the machine under **Runs on** on a check station (`machine: <name>` in the YAML).

At run time Workbench copies the run's files (tracked and untracked-not-ignored; never `.env`, key or certificate files, which the transcript lists), runs the command there and uses its exit code. Build output stays on the machine between runs; deleted files are removed there. Stop ends the command on the machine. The machine needs `sh` and `tar` (Linux or macOS). Machines are saved on your computer only, so each developer maps the same name to their own host. A run is refused if a pipeline names a machine you have not set up; it never runs locally instead. Agent steps still run on this computer, and nothing is copied back.

## Cost and tokens

A step's panel splits its tokens into new and cached (sent again, far cheaper). For Claude Code steps it also shows the peak context, the first call's size, the number of calls and, under **What filled the context**, the five largest tool results of the main agent.

Hover (or tab to) a run's or a step's cost or tokens to see them per model, one row per model: input, cached input, cache write and output, each with its rate per 1M tokens. A rate shows as "–" when calls of that model were billed at different rates (Claude's cache-write rate depends on how much was cached for 5 minutes or 1 hour). Tokens count all four. Providers don't cache output, so there is no cached output.

| Agent | Tokens from | Cost from |
| --- | --- | --- |
| Claude Code | its result, per model | the cost Claude Code reports; list rates are shown when they add up to it |
| GitHub Copilot | the session's event log (`~/.copilot/session-state`) | the AI-credit rate Copilot recorded for each request, at $0.01 a credit |
| Codex | the session's log (`~/.codex/sessions`) | OpenAI's list rates (long-request rates above 272k input tokens) |

`workbench cost` lists recent runs; `workbench cost <run id>` breaks one down from the run store, read-only: each step's cost, rounds, calls, context size, cache writes and sessions; a session whose cache was written again after a pause; files read again in another session; and the largest tool results.

A Claude Code step that reads a PNG or JPEG in the project larger than 1280 px reads a copy at 1280 px on the long side instead (macOS, with `sips`; the project's file is not changed). A 2200×1440 screenshot drops from about 4,600 tokens to about 1,400, and it stays in the context for every later call.

Codex reports no dollars for a ChatGPT sign-in, so its figure is what the tokens cost at API list prices, not a bill. The rates are built in (`src/workbench/usage.py`, checked 2026-12-01). To change or add one, put `{"model-id": {"short": [input, cached, write, output], "long": [...]}}` in `~/.workbench/prices.json`; a model with no price shows its tokens and a note in the transcript, and costs nothing against the budget. The run budget counts all three agents; only Claude Code can be stopped mid-step, so Codex and Copilot are checked between steps. Figures recorded before this version are not recalculated.

## Run inputs and questions

While the run waits for you, the lower row is one Your turn panel. For a gate or input step it shows your decision, what you're deciding on (the last message of the station it reviews) and the files it changed; a failed check shows the end of its output instead. For a question or a permission the card takes the middle too. Claude Code's questions are listed on the left (with your answer under each one you've answered; click one to go to it) and the current question's options and your own answer are on the right, with Previous and Next. Keys 1–9 pick, arrows move, and a single-choice pick moves on by itself. **Full transcript** shows the usual panels for that station. Once you answer, they come back.

- `inputs:` in a pipeline adds fields to the Start form (`text`, `longtext`, `choice`, `multichoice`, `links`, `files`, `yesno`). A `type: input` step (with `fields:`) stops the run and asks for them in a Your turn card. Every value is listed at the top of later agent prompts. A text value over 1,500 characters (a pasted BRD) is written to `~/.workbench/runs/<id>/inputs/_text/<field>.md` instead, and the prompt gives its path and first 300 characters: a step reads it only if it needs it. A step that continues a session isn't sent the values again, because that session already has them.
- Picked files are copied into `~/.workbench/runs/<id>/inputs`. Claude Code steps can only read them; Copilot can write there, and Codex reads them through its sandbox.
- Claude Code questions (AskUserQuestion) show as Your turn cards and the answer reaches the agent. A message sent to a step while it is asking you something is held, not used to cancel the ask: it reaches the agent once you have answered (or you are told the step finished first). Codex and Copilot can't ask.
- Claude Code steps can invoke plugin skills (checked live with `ponytail:ponytail-help`).

## Fix loop: send a failed check back

```yaml
- id: run-tests
  type: check
  run: mvn -q test
  on_fail: implement   # an earlier agent or action step
  max_attempts: 3      # runs of the check, the first included; default 3, at most 10
```

When the check fails and it has tries left, the `on_fail` step runs again. It continues its own session while that is cheap: under 100k tokens, and last used less than an hour ago (Claude Code's cache lasts an hour; after that the whole session is written to the cache again at twice the input price). Otherwise it starts a new session with its own last `## Handoff`, and its work is in the files. A gate's send-back follows the same rule. Its prompt ends with `The check "<run>" failed (exit N, try k of max). End of its output:` and the last 8,000 characters of the output. Every step from the `on_fail` step to the check runs again, so a gate between them asks again. The feed says `Run tests failed (try 1 of 3). Sent to Implement with its output.` When no tries are left, you get the usual retry or stop card; Retry gives the loop its full count again. A check that runs at the same time as another station can't use `on_fail`. Each try costs money; the run budget still applies.

## Re-run from a step

Open an ended run (done, failed or stopped), pick a station and press **Re-run from here**. You get a new run of the same pipeline, with the same start inputs, budget, title and branch. Steps before that station (before its whole group, if it runs at the same time as another) are carried: they count as done at no cost, and their sessions, outputs and input answers are copied. The new run uses the pipeline file as it is now, so to change a prompt, save the pipeline first. Files are not rolled back. A step before the chosen one that is new, or that didn't finish in the old run, refuses the re-run. The new run's header links to the run it came from.

## Skip a station that isn't needed

Two ways, on an agent or action step; in the editor, pick them under **Runs**.

`when_ask:` is a yes/no question that a small agent (Haiku 5.5, high effort, for Claude Code) answers from the run's inputs and any `{{ step-id.output }}` in the question. It runs in an empty folder, so it can't touch the project, and costs a small call. If it gives no clear answer, the step runs.

`when:` is a shell command run in the run's folder just before the step. Exit 0 runs the step; anything else skips it, with no agent session and no cost. A step takes `when` or `when_ask`, not both. The station shows **Skipped**, and `{{ step-id.output }}` of it reads `(step-id has no output)`. A gate that sends back to a skipped step gives its note to the steps after it, so send back to a step that always runs.

```yaml
- id: ux-design
  type: agent
  when: grep -qx 'ui: yes' notes/brief.md
  prompt: Design the screens.
```

## Step outputs in prompts

`{{ step-id.output }}` in a prompt (or a prompt file) puts in that step's result: an agent or action step's last message, or the end of a check's command output, up to 20,000 characters each. The step must come earlier, and not at the same time. Gates and input steps have no output; input values are already at the top of every prompt. After a send-back or a fix loop the latest output is used. A step with no output yet becomes `(step-id has no output)`.

A later prompt gets only the hand-off, not the whole reply. An agent step whose output a later prompt names is asked to end its reply with a `## Handoff` section (decisions, file paths, open questions, under 300 words), and only that section is put in. An output with no such section, such as a check's command output, goes in whole. The step's panel still shows the full reply.

## Prompt files

`prompt_file: prompts/review.md` on an agent or action step keeps its instructions in a file, relative to the pipeline file's folder and inside the project. A step takes `prompt` or `prompt_file`, not both. The file is read when the step runs. The editor shows it read-only; edit the file itself.

## Start a run from the terminal

    workbench run <pipeline> [project] [--input key=value ...] [--title T] [--branch B] [--budget USD] [--wait]

Workbench must be running. `<pipeline>` is a name (`jira-to-mr`) from the project's pipelines folders, or a `.yaml` path; `project` defaults to this folder. Repeat `--input` for a list field. A `files` field takes local paths, and a `yesno` field takes yes or no. It prints the run's link. With `--wait` it prints each step as it finishes, and the link again when the run needs you. Exit codes: 0 done, 1 failed or stopped, 2 couldn't start.

The server writes its address and two tokens to `~/.workbench/server.json`, readable only by you, and deletes it on exit. The CLI uses its own token, which the web page never sees; only that token may pass local file paths.

## Run slots

One run per folder at a time, or one per branch when each branch has its own worktree under `~/.workbench/worktrees`. A second run for the same slot queues until the first finishes.

## Push alerts

Project settings, **Push alerts**: add a Slack incoming webhook, a Google Chat space webhook, or any URL that takes a JSON POST (`{text, event, project, run, title, step}`). Each webhook picks its events: an agent question, a permission, an input, a gate, a failed check, a used budget, a review or hand-off asked of a teammate, a hand-off coming back, a run done or failed. Webhook URLs are secrets, so they are saved on this computer only. A webhook that fails never stops a run.

## Run report

**Report** on a run shows a markdown summary to paste into a ticket or pull request, or download as `.md`. Every claim carries its evidence: each check's command, exit code and output, each review's decision with who made it and when, and the changes and commits as git reports them.

The team owns the layout: put `report.md` next to the pipeline (for example `.claude/pipelines/report.md`) with placeholders: `{{ title }}`, `{{ run }}`, `{{ pipeline }}`, `{{ status }}`, `{{ branch }}`, `{{ started }}`, `{{ duration }}`, `{{ cost }}`, `{{ tokens }}`, `{{ summary }}` (the last agent step's output), `{{ steps }}`, `{{ checks }}`, `{{ reviews }}`, `{{ changes }}`, `{{ commits }}`, `{{ inputs }}` and `{{ <step>.output }}`. An unknown placeholder stays as written. Without a template the built-in layout is used.

A prompt can include `{{ report }}`: the report so far goes in. A last step that ships the work, whatever the git host:

```yaml
- id: ship
  name: Open the pull request
  type: agent
  prompt: |
    Commit the work, push the branch and open a pull request (GitHub) or merge request (GitLab)
    with the CLI or MCP server this repo uses. Use this as its description:
    {{ report }}
```

## Teammates: reviews and hand-offs

Everything stays on each computer, except what a teammate must see or act on. That goes through one database per project.

1. One person creates a Postgres database (Supabase, Neon, or your company's). Each teammate pastes its URL in Project settings, **Shared with your team**. The URL is saved on their computer only. `sqlite:///path` works to try it alone.
2. Teammates are matched by the repo's `origin` remote; each person is their `git config user.email`.
3. In the pipeline editor, set **Assigned to** on a station (`assign: ana@company.com` in the YAML). On a stage, **Assign all of stage** sets it for every station in the stage.

- **A gate assigned to a teammate is a review.** The run pushes its branch and asks them. Their Workbench lists it under **For you**, with the run report; they approve or send it back with a note, and the gate takes their answer. You can still answer it yourself.
- **Other steps assigned to a teammate are handed off.** Consecutive steps with the same person go together, so a whole stage can go to QA. The run commits its work (never secret files), pushes the branch and waits. The teammate presses **Accept and start**: their Workbench fetches the branch and runs just those steps, starting from your outputs, input answers and the run report. When they finish it pushes, and your run pulls and carries on. The graph shows who has the steps (`With Ana · 1/2`). If they decline or their run fails, your step fails with their note; re-run from it once it's sorted.
- Only the request, the run report, step outputs and the answer go in the database. Transcripts, sessions, costs and secrets stay local, and the teammate's steps start a fresh session.
- Hand-offs and reviews push, so run them on a branch other than `main`. Runs read the pipeline from the project folder, so the teammate needs the pipeline in their copy (pull first).
- Without a shared database, assigned steps run on your computer as usual. To verify on a VM, use a check station on a machine (above), not a teammate.

## Security

- Listens on localhost only and rejects any other Host header.
- Answers only its own page and programs on this computer: a request that a browser marks as coming from another website (`Origin`, `Sec-Fetch-Site`) is refused, so a page you visit can't start runs. Other programs and users on this computer can reach it, as with any local dev server.
- Workbench never sends run data to LangSmith, even when LangSmith tracing is switched on in your shell.
- Secret files are denied to Claude Code steps (not to Codex or Copilot, see above), and secrets are redacted from logs and transcripts.
