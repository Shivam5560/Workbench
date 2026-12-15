# SDLC pipeline (`../sdlc.yaml`): how it works

Kept here, not as YAML comments, because saving the pipeline in Workbench's editor rewrites the YAML and drops comments.

## Sessions (each agent session's starting context is billed, so there are seven)

| Session | Stations | Model |
|---|---|---|
| Intake, then Define | discover → spec → design → plan (`session: continue`); intake runs before it in its own session, and discover gets its hand-off (`session: handoff`) | intake haiku/high; discover and spec opus/medium; design and plan opus/low |
| Build | build, and every fix round or send-back: they continue its session while it is under 100k tokens and its cache is warm (under an hour), else a new session with its last hand-off | sonnet/medium |
| Review | code review and UX review in parallel, then QA (all fresh) | opus/medium, sonnet/medium, sonnet/medium |
| Ship | commit, push, PR/MR, Jira comment | haiku/high |

Checks (`workspace`, `spec-ok`, `plan-ok`, `verify`, `secrets`, `freeze`, `verdict`) are shell commands and cost nothing.
Build says `session: handoff`: a new session with the plan station's summary. QA and Ship say `session: fresh` explicitly: `continue` would join the nearest earlier session (the Define
session, or a reviewer's), which is never what they want. Workbench's editor allows at most 2 stations in a parallel
group, so QA runs after the two static reviews; it also runs the app, so it is better alone.

## Context

`context: project` everywhere: this project's CLAUDE.md and `.claude/settings.json` (its enabled plugins:
superpowers, ponytail, impeccable, taste-skill, ui-ux-pro-max, playwright, atlassian), without personal plugins or
claude.ai connectors. Checked: under `project`, the Atlassian (Jira) and Playwright MCP servers connect once the
project enables them, so no step needs `full`. `lean` would remove skills and MCP, which every agent step here uses.
Adding it to a project (**Add SDLC pipeline** on the project's page) copies `sdlc.yaml` and this folder, and enables the plugins above that you have installed in the project's `.claude/settings.json`.
The requirement text reaches stations as a file path once it is over 1,500 characters; intake copies it into `.sdlc/requirement.md`, which later stations read.

## Loops and gates

- `spec-ok` fails → `spec`, 2 runs. Gate **Spec review** sends back to `spec`.
- `plan-ok` fails → `plan`, 2 runs. Gate **Approve build** sends back to `plan`; nothing is built before it.
- **UX design** is skipped unless a Haiku decider says it is needed (`when_ask`); **UX review** is skipped when
  the brief says `ui: none` (`when`). The "UI design" start field forces or skips the design.
- `verify` (`.sdlc/verify.sh`, written by Build, 20-minute ceiling) fails → `build`, 4 runs.
- `secrets` fails → `build`, 2 runs.
- `verdict` (all three review files say `VERDICT: PASS`) fails → `build`, 3 runs; failing findings reach the builder.
  Every round re-runs verify, secrets, freeze and all reviews, scoped to the fix: `freeze` writes `fix.patch`
  (what changed since the last review), reviewers check their earlier findings and the fix, and QA re-tests
  failed ACs and ACs the fix touched. The builder fixes blockers, majors and QA failures; other minors wait in
  `build-notes.md` `## Deferred` and reach the PR as follow-ups.
- Gate **Approve push** sends back to `build` with your note; everything after it runs again.

## Files

`.sdlc/` is the pipeline's scratch folder: git-excluded through `.git/info/exclude` and wiped by `workspace` at the
start of each run. `requirement.md`, `discovery.md`, `brief.md` (key: value facts every later station and check
reads), `verify.sh`, `base` (the base commit), `preexisting-untracked.txt` (never shipped), `change.patch`
(+ `change.prev.patch`), `round-tree`, `fix.patch` and `fix-files.txt` (later rounds), `reviews/{code,ux,qa}.md` and `reviews/previous/`, `build-notes.md`, `pr.md`.
`freeze` moves the last round's verdicts into `reviews/previous/` before reviewers run, so a stale PASS can't pass.
Spec and plan go to `docs/superpowers/{specs,plans}/` (or the repo's own docs convention) and ship with the change.
Check commands are inline in the YAML, not script files, because a run on a branch works in a worktree that holds
tracked files only; prompt files are read from the project folder.


## Models

Complex stations: Opus 5.5 low or medium. Daily work: Sonnet 5.5 medium. Basic work and the skip decision: Haiku 5.5 high.
