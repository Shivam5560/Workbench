# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

UI: TypeScript + React (decision D4 in 2026-11-26-pipeline-workbench-design.md). Backend: Python + FastAPI + LangGraph. Served locally from a command on PATH that opens a browser tab.

## Users

Developers on the team, each running the tool on their own machine. Typical scene: the workbench tab sits beside their IDE; they glance at run progress and answer gate and permission cards when a run needs them. The developer who started a run is the one who approves its gates.

## Product Purpose

Build and run free-form agent pipelines (agent steps, human gates, branches, rework loops) per project folder, with several projects open at once. Replaces pipe-ui.exe, whose UI was judged too cluttered and hard to use. Success: a developer can tell at a glance what each run is doing and what it needs from them, and answer it in one action.

## Positioning

A local, team-owned pipeline workbench: pipelines are plain YAML in the project (`.claude/pipelines/`), Claude steps run with the project's own CLAUDE.md, skills, hooks and MCP servers, and no tool runs unseen.

## Operating Context

- Open any folder; `.git` and `.claude` optional.
- Screens: project switcher/home, project page (pipelines, default, run history), pipeline canvas editor, live run view (steps, transcript stream, gate card, permission card), run history and audit.
- Long-running runs; the user is mostly elsewhere and returns when pinged.

## Capabilities and Constraints

- Only Claude Code provider in v1.
- Per-run metadata: step status, gate decisions, cost and tokens, outputs, audit trail.
- Never read or log secrets.
- Open decisions: tool name (none yet), step types for v1, packaging (see design doc §7).

## Evidence on Hand

No real runs, users or screenshots exist yet. All demo data in mockups is synthetic and must be labelled so.

## Product Principles

1. What needs me now is always the loudest thing on screen; everything else is quiet.
2. One action answers a gate or permission request.
3. Pipelines are data the team owns, never hidden behaviour.
4. Calm by default: progress is ambient, not noisy.
