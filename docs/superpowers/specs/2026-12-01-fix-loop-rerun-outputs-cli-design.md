# Fix loop, re-run from a step, step outputs, `workbench run`, prompt files

## Why

Pipelines still need a person watching them. A failed test stops the run. A bad step means starting over and paying again for the good steps. A later step can see an earlier one's result only by continuing its whole session. Runs can be started only from the browser. Long prompts are hard to edit inside YAML. These five changes remove that work. Each is something a developer would use on most runs.

## Goals

1. **Fix loop:** a failed check sends its output to an earlier step and runs again, up to a set number of tries.
2. **Re-run from a step:** start a new run from step X. Steps before X are not run or paid for again.
3. **Step outputs in prompts:** `{{ step-id.output }}` puts an earlier step's result into a prompt.
4. **`workbench run`:** start a run from the terminal, and wait for it if you want.
5. **`prompt_file:`:** keep a step's prompt in its own file.

## Non-goals

- Rolling back files. A re-run or a fix loop leaves earlier edits in the folder, as a send-back does today.
- Running without a server. `workbench run` needs a Workbench that is already running.
- Rewinding a run in place. Finished runs keep their no-checkpoint cleanup policy.
- Any other template syntax: no filters, conditions or loops.

## Anti-goals

- A fix loop that spends money without anyone noticing. Every try shows in the feed, and the run budget still applies.
- A new run that hides where it came from. A re-run always names its source run and step.

## Approaches (for re-run from a step)

- **A, picked:** a new run in the same folder. Steps before X count as done, and their sessions, outputs and input values are copied over. It uses the pipeline file as it is now, so you "edit the prompt" by saving the pipeline first. History stays clear: run 41 came from run 40 at step X.
- **B, rejected:** rewind the same run. It needs checkpoints kept for finished runs, which undoes the cleanup policy, and it overwrites history.

## Design

### 1. Fix loop (check steps)

```yaml
- id: run-tests
  type: check
  run: mvn -q test
  on_fail: implement   # an earlier agent or action step
  max_attempts: 3      # default 3; counts the first run
```

- When the pipeline loads, these are rejected: `on_fail` pointing at a later step, at a step in the same parallel group, or at a gate, check or input step. Also rejected: `max_attempts` without `on_fail`, and `max_attempts` below 1 or above 10.
- When the check fails and tries are left, it works like a gate send-back. Every step from the target's group up to the check goes back to `wait` (the whole group if the target is in a parallel group). The target gets a note: `The check "<run>" failed (exit N, try k of max). End of its output:` followed by the last 8,000 characters. The steps after the target up to the check also see the note, as with a review note. The note clears when the check passes.
- The target continues its own earlier session, so it remembers what it did. This works for agents that can resume a session; otherwise it starts fresh with the note.
- Tries are counted per check in the run state. When none are left, the existing "check failed: retry or stop" card opens. Retry there resets the count.
- Feed line: `Run tests failed (try 2 of 3). Sent to Implement with its output.`
- Editor: the check inspector gets **On fail, send to** (a list of earlier agent and action steps, or nothing) and **Tries**. The run graph draws the loop back edge as it does for `on_send_back`.

### 2. Re-run from a step

- Allowed on an ended run (done, failed or stopped) for any station in it. API: `POST /runs/{id}/rerun {"from_step": id}`.
- It creates a new run with the same project, pipeline file, title, branch, budget and start inputs. The run records `from_run` and `from_step`.
- The new run loads the pipeline file as it is now. If X is no longer in it, the request fails with the reason.
- Steps before X's group are marked `done` and labelled "carried from run N". Their sessions (so `session: continue` works), outputs (for `{{ }}`) and input-step values are copied. Carried steps cost $0 in the new run.
- The graph starts at X's group (the whole group if X is in a parallel group). The start group is saved on the run, so a recovered run builds the same graph.
- It goes through the normal start path, so slot queueing, agent checks and machine checks all still apply.
- UI: a **Re-run from here** button on the station panel of an ended run. It opens the new run. The new run's header links to its source run.

### 3. Step outputs in prompts

- Syntax: `{{ step-id.output }}`, with spaces inside the braces optional. It works in `prompt` and in `prompt_file` contents.
- An agent or action step's output is its final message, kept in full up to 20,000 characters (providers cut it to 500 today; that cut moves to display only). A check step's output is the end of its command output (20,000 characters, already stored).
- At load time the referenced step must exist and come before the referencing step, not in the same parallel group. Gates and input steps have no output. Input values already appear in every prompt.
- At run time the latest output wins, which matters after a send-back or fix loop. A step that has no output yet becomes `(step-id has no output)` and the transcript says so.
- Outputs are stored with the run in the store, not in the checkpoint state, which keeps only ids and statuses.

### 4. `workbench run`

```
workbench run <pipeline> [project] [--input key=value ...] [--title T] [--branch B] [--budget USD] [--wait]
```

- When the server starts it writes `~/.workbench/server.json` (`url`, `token`, `pid`; mode 0600) and deletes it on exit. The CLI reads that file. If the file is missing or stale it prints `Workbench isn't running. Start it with: workbench` and exits with 2.
- `<pipeline>` is a pipeline file name (`jira-to-mr` or `jira-to-mr.yaml`) under the project's agent folder, or a path. `project` defaults to the current folder.
- `--input` can be repeated. A list field takes the flag more than once. A `files` field takes local paths, which go through the same picked-files check as the browser. A `yesno` field takes yes or no.
- It prints the run's URL and id. With `--wait` it follows the run, prints each step as it finishes, and prints the URL whenever the run needs you. Exit codes: 0 done, 1 failed or stopped, 2 could not start.
- It calls the same start endpoint the Start form uses, so validation errors read the same.

### 5. `prompt_file:`

```yaml
- id: review
  type: agent
  prompt_file: prompts/review.md   # relative to the pipeline file's folder
```

- A step takes `prompt` or `prompt_file`, never both. The file must exist and stay inside the project; this is checked at load.
- The file is read when the step runs, the same way pipelines are reloaded live.
- Editor: the inspector shows the file path and its contents, read-only, with "Edit in <file>". Switching a step between inline and file is not in scope.

## Left to the builder

- Exact state keys, store columns and migrations.
- How the CLI's `--wait` follows a run: polling or the event stream.
- Feed and transcript wording, within the house style.
- Test layout: one test per behaviour above, plus a fake-provider end-to-end test of a fix loop and a re-run.
