# workbench

Local tool that runs agent pipelines (YAML) on your projects, with a web UI.

## Install

Build the web app first (`uv build` and `uv tool install` package whatever is in `src/workbench/static/`):

    npm --prefix web ci && npm --prefix web run build
    uv tool install .

Run `workbench [path-to-project]`. Options: `--port`, `--no-browser`.
Update: pull, rebuild the web app, then `uv tool upgrade workbench` (or `uv tool install --force .`).
Demo mode with a fake provider (no Claude calls, no cost): `WORKBENCH_FAKE=1 workbench`.
Share it: `packaging\release.bat` (Windows) or `sh packaging/release.sh` builds `dist/workbench-<version>.zip` with the wheel, `start.bat` and `start.sh`. Recipients unzip it and double-click `start.bat` (or run `sh start.sh`); they only need uv.

## Where things live

- App home: `~/.workbench` (override with `WORKBENCH_HOME`): run store, settings, and `worktrees/`.
- Pipelines, per agent, inside each project: `.claude/pipelines/*.yaml` (Claude Code), `.codex/pipelines/*.yaml` (Codex), `.github/pipelines/*.yaml` (GitHub Copilot).

## Agents and linked folders

- Pick the project's agent in Project settings. Pipelines live per agent (see above); new ones are saved under that agent's folder.
- `stage:` on a step (e.g. `Plan`, `Build`, `Verify`) groups consecutive steps into a labelled band on the run graph, with a done count. Optional; leave it out and the graph has no bands.
- `model:` on an agent or action step picks its model. For Claude Code the editor offers Opus, Sonnet and Haiku (a full model name typed in the YAML also works); Codex and Copilot take their own model names as free text, because their lists change often. Left out, the agent uses its own setting. Claude Code follow-ups after a step use that default.
- `effort:` on an agent or action step sets reasoning effort: `low`, `medium`, `high`, `xhigh` or `max`, picked in the editor next to Model. Claude Code passes it as `--effort`; Codex sets `model_reasoning_effort` and treats `max` as `xhigh`. Copilot has no effort setting. Left out, the agent uses its own setting.
- Codex (`codex`) and GitHub Copilot (`copilot`) must be installed and logged in with their own CLIs. Workbench never handles their credentials.
- Codex runs with a workspace-write sandbox and no network; Copilot gets file read/write tools only, no shell or URLs. Neither can stop to ask. Claude Code steps run in auto mode: routine actions go ahead without asking, and you see a Your turn card only for a question, a linked folder set to ask, or an action auto mode won't take on its own. Only Claude Code steps take messages. Gates and Input stations pause the run whatever the agent.
- Linked folders are other repos a step may use (named in `linked_folders:`, suggested from CLAUDE.md). Access is ask, read only, read and write, or never. Claude Code asks before using a folder set to ask; Codex and Copilot can't ask: Codex is handed only read and write folders, Copilot is handed read and read-and-write folders and can write to either. Workbench can't fence what they read: both can read folders set to Never allow, and secret files such as `.env`. Only Claude Code is kept out of those.
- Settings, including "Always allow" answers, are saved in `~/.workbench`, never inside the project.

## Run inputs and questions

- `inputs:` in a pipeline adds fields to the Start form (`text`, `longtext`, `choice`, `multichoice`, `links`, `files`, `yesno`). A `type: input` step (with `fields:`) stops the run and asks for them in a Your turn card. Every value is listed at the top of later agent prompts.
- Picked files are copied into `~/.workbench/runs/<id>/inputs`. Claude Code steps can only read them; Copilot can write there, and Codex reads them through its sandbox.
- Claude Code questions (AskUserQuestion) show as Your turn cards and the answer reaches the agent. A message sent to a step while it is asking you something is held, not used to cancel the ask: it reaches the agent once you have answered (or you are told the step finished first). Codex and Copilot can't ask.
- Claude Code steps can invoke plugin skills (checked live with `ponytail:ponytail-help`).

## Run slots

One run per folder at a time, or one per branch when each branch has its own worktree under `~/.workbench/worktrees`. A second run for the same slot queues until the first finishes.

## Security

- Listens on localhost only and rejects any other Host header.
- A new random token is generated at every launch; API calls need it.
- Secret files are denied to Claude Code steps (not to Codex or Copilot, see above), and secrets are redacted from logs and transcripts.
