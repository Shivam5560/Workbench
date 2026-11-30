# Run a station on another machine

Date: 2026-12-01. Status: approved in advance by the owner, who delegated the recommended decisions.

## Intent
Verify a build on a different machine (another OS, a bigger box, a CI-like host) from the same pipeline run.

## Approaches
| Approach | Trade-off | Verdict |
| --- | --- | --- |
| SSH from this computer: copy the run's files, run the command, read the exit code | Needs only `ssh` here and `sh`, `tar` there. One-way copy. | **Chosen** |
| A Workbench agent daemon on each machine | Live files and agent steps, but a service to install, secure and update | Later, if agent steps need it |
| Push a branch and trigger CI | Nothing to build, but needs a commit, a CI system and its setup per project | Rejected: slow loop, project coupling |

## Decisions
1. **Scope.** `machine:` is allowed on `check` steps. Agent and action steps are rejected with a clear message.
2. **Machines are local.** Name, SSH destination and folder are saved in this computer's Workbench settings. A pipeline names a machine; it can never supply a host. So a pipeline from a repo cannot send code anywhere you did not set up.
3. **No silent fallback.** An unknown machine name refuses the run start (and fails the step). A check never runs locally when it names a machine.
4. **Auth.** The user's `ssh` config, agent and keys, with `BatchMode=yes`. Workbench stores no secret. `WORKBENCH_SSH` replaces the `ssh` command if needed.
5. **Files.** Tracked and untracked-not-ignored files (submodules too); outside git, everything but common dependency folders. Secret-named files (`.env`, `*.pem`, keys) are never sent, and the transcript lists them.
6. **Remote folder.** One per computer and run folder, so build caches stay between runs. Files sent last time are removed before each copy, so deletions carry over. Ignored build output stays.
7. **Stop.** The remote shell watches its input; when the connection drops, it ends the command's process group.
8. **Remote OS.** Linux and macOS (POSIX `sh`, `tar`). Windows can drive, but not be, a machine.

## Not now
Agent steps on a machine (each needs its CLI, login and session logs there); copying build output back; incremental copy (rsync); one check fanned over many machines (use two checks in a parallel group); cleaning old remote folders.
