# Context report, and choosing where a run works from a description

## Why
Run 8 used 1.5M tokens and nothing in Workbench showed what filled the context. And a run on another branch always
got a worktree, which holds tracked files only (no .venv, node_modules or local indexes).

## 1. Context report (Claude Code steps)
Per step: model calls, first-call and peak context, new vs cached tokens, the five largest tool results.
Measured from the main agent's responses; a subagent's own context is not part of it. Codex and Copilot show
new vs cached only.

## 2. Where a run works
- You describe the work and pick which agent decides. It answers `branch` (new branch in the project folder) or
  `worktree`, a branch name and a reason, or one clarifying question with options.
- Nothing happens until you press Start; you can change every part.
- `branch` with uncommitted changes is not refused: you choose to bring them along, stash them, or commit them first.
- Refused while another run is using the project folder: switching would pull the files from under it.

## Approaches considered
- One-shot call through the existing `run_step` in an empty temp folder (chosen: works for all three agents,
  and the decider cannot touch the project).
- A new `decide` method on each provider (three implementations for the same thing).
- Keyword rules without a model (can't read "quick fix" vs "try this alongside").
