# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Solo developers who run coding agents (Claude Code, Codex, GitHub Copilot) on their own projects, on their own machine. A developer may assign a stage of a run to another developer; the run, its outputs and the handoff are then shared through an optional per-project database. The receiver continues from that step.

## Product Purpose

Workbench runs agent pipelines, written in YAML, on a project, and shows each run in a local web UI. A developer starts a run, watches its steps on the run graph, answers when it is their turn, and reviews outputs, checks and cost. Success: the same plan → build → verify flow runs the same way every time, and the developer only steps in where a human is needed.

## Positioning

- **Repeatable YAML pipelines:** stages, gates, input stations, checks and a fix loop, kept in the project (`.claude/pipelines`, `.codex/pipelines`, `.github/pipelines`).
- **Local-first, no hosting:** runs on the developer's machine with their own CLI logins. No server, no account. Sharing goes only through an optional database URL.
- **Multi-agent, one UI:** Claude Code, Codex and Copilot steps in one pipeline and one run graph.
- **Cost and context visibility:** tokens (new and cached), cost per step and per model, peak context, and what filled the context.

## Operating Context

- Started with `workbench [project]` (opens http://127.0.0.1:9999) or from the release zip (`start.bat`, `start.sh`). Demo mode without agent cost: `WORKBENCH_FAKE=1`.
- Used next to the developer's editor and terminal, often for long runs that the developer checks between other work.
- Agent steps run in auto mode. The developer is asked only for inputs, agent questions, linked folders set to ask, and actions auto mode will not take ("Your turn").
- Checks can run on other computers over SSH (Machines).
- Planned order of team features: push alerts (Slack / Google Chat webhooks), run report from a project template with linked evidence, then the shared database with stage handoff, reviews and ticket claim. A stage is assigned to a person, never a VM.

## Capabilities and Constraints

- Backend: Python (FastAPI + LangGraph). Web app: React in `web/`, built into the package.
- The API accepts only `127.0.0.1:<port>` / `localhost:<port>` and refuses cross-site browser requests. There is no launch token.
- Only requests, reports, outputs and answers go to the shared database. Transcripts, sessions, costs and secrets stay local. Secrets live in `~/.workbench`, never in the project.
- Workbench never handles Codex or Copilot credentials. It cannot fence what Codex and Copilot read.
- Terminology: pipeline, step, station, stage, gate, check, run, run graph, linked folder, machine, handoff, "Your turn".
- Rejected: hosted workers, git-branch shared store, pipeline stats, triggers/cron, headless VM workers.

## Brand Commitments

- Name: Workbench.
- Audience is developers; the user treats top-class UI polish as the main selling point.
- Copy is short and plain, in a Simplified Technical English style: active sentences, one idea per sentence, one term per thing.

## Evidence on Hand

None yet: no users, testimonials, case studies, metrics or press. Future work must not invent any. Real material available: the README, the pipeline YAML examples in projects, and demo-mode runs (`WORKBENCH_FAKE=1`).

## Product Principles

1. The developer steps in only where a human is needed; everything routine runs on its own.
2. Local first. Anything shared is opt-in and limited to what another person must see or act on.
3. Show the truth of a run: state, cost, context and evidence, never hidden or rounded away.
4. Same pipeline, same result, whichever agent runs a step.
5. Be honest about limits (for example, what Codex and Copilot can read).
