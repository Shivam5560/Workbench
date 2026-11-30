# Run inputs, input steps and question cards: design

Date: 2026-11-30. Status: draft for approval.

## Why

The SDLC pipeline (ported from knit-service's `sdlc-workflow.md` into broker-buddy) needs what a Claude Code
session gives it: a real start input (a Jira ticket, links, documents) and dropdown answers at the points
where a choice is needed (spec decisions, the branch-review depth). Workbench today has neither:

- Start run takes only a title and a branch. Since cdcd6bd the title reaches every agent step, but there is
  no way to hand over files, links or several values.
- A Claude step that calls `AskUserQuestion` shows up as a "wants to use AskUserQuestion" permission card with
  raw JSON. Allow returns no answer, so the agent gets nothing back.
- The line map draws gates differently and every other station the same, so you can't see where a run will
  stop for you.

Success: an SDLC run starts with the ticket, links and docs filled in on the Start form, stops at a dropdown
card for the review depth, shows agent questions as proper choice cards, and every station's kind is visible.

## Goals

1. **Typed fields**, one schema used in three places: start inputs, input steps, question cards.
2. **Start inputs**: a pipeline's `inputs:` block becomes fields on the Start run form.
3. **Input step**: a new step `type: input` pauses the run with a form card; its answers go to later steps.
4. **Question cards**: an agent's `AskUserQuestion` call is answered through a dropdown card.
5. **Files**: attached files are copied into the run's folder and given to steps read-only.
6. **Station kinds** are visible on the line map, the station card and the editor.
7. **SDLC pipeline** in broker-buddy uses all of the above.

## Non-goals

- Questions from Codex or Copilot steps (their CLIs can't stop to ask; unchanged from Plan 4).
- Uploading files through the browser (the native file dialog is used, as for Open folder).
- Field validation beyond required/options (no regex patterns, no Jira lookups at start).
- Conditional fields, or "at least one of" rules across fields.

## Anti-goals

- An input or answer that silently doesn't reach the agent. Every value must appear in later prompts.
- A question card that can't be answered (e.g. Other missing, or a multi-select drawn as single).
- Copying a picked file the user didn't pick, or giving steps write access to the copies.

## Constraints

- Pipeline YAML stays backwards compatible: files without `inputs:` or input steps load as before.
- Step ids stay unique across the pipeline; field ids must be unique across the whole pipeline too, so a
  value has one name everywhere.
- Each agent step is a fresh session (resume only after a restart), so values travel in the prompt.
- Runs survive a Workbench restart (LangGraph checkpointer). Inputs and answers must too.
- Windows-first: the file dialog is tkinter, like `/api/pick-folder`, and 501 when there's no display.

## Approaches considered

- **A. Typed fields in three places (picked).** `inputs:` on the pipeline, `type: input` steps, and question
  cards for `AskUserQuestion`. Predictable: the pipeline author decides where dropdowns appear. Biggest build.
- **B. Start form + agent questions only.** Typed start fields; mid-run choices only when the agent asks.
  Less YAML, but a dropdown appears only if the agent remembers to ask, and each question costs agent time.
- **C. Agent questions only.** No form changes; the first step asks. Least work, but a run can't be queued
  with its input ready and files can't be attached.

The user picked A, and picked copying attached files into the run (over passing original paths, which
would trigger linked-folder prompts and break when files move).

## Design

### Field schema (pipeline.py)

```yaml
- id: jira            # [A-Za-z0-9][A-Za-z0-9._-]*, unique across the pipeline
  label: Jira ticket
  kind: text          # text | longtext | choice | multichoice | links | files | yesno
  required: false     # default false
  help: ABC-123       # placeholder / hint, optional
  default: ...        # optional; type must fit the kind
  options:            # choice / multichoice only, at least 2; the first is the recommended one
    - Medium
    - { label: Low, description: Fast, fewer findings }
```

Values: text/longtext → string; choice → one option label; multichoice → list of labels; links → list of
URLs (http/https only); files → list of copied file paths; yesno → bool. An empty optional field is left out.

### Start inputs

- `Pipeline.inputs: list[Field] = []`.
- `/api/projects/{key}/pipelines` already returns pipeline info; it now includes `inputs`.
- Start run form: below Title and Branch, one control per field (text input, textarea, select, checkbox
  group, a links list with Add, a Choose files button with the picked names and Remove, a checkbox for
  yesno). Required fields are marked and block Start run until filled.
- `StartRun` gains `inputs: dict[str, Any] = {}`. The server validates against the pipeline (unknown ids,
  required, option labels, link scheme, file paths exist and are files) and answers 422 with the field id.
- Files: on start, each picked file is copied to `<home>/runs/<run_id>/inputs/<name>` (a name clash gets
  `-2`, `-3`). Limit 50 MB per file and 200 MB per run; over the limit is a 422 before anything is copied.
  The stored value is the copied path.
- Stored in a new `runs.inputs TEXT` column (JSON), added with `ALTER TABLE` when missing.
- `POST /api/pick-files` opens a tkinter multi-file dialog (same lock / 409 / 501 rules as pick-folder) and
  returns `{"paths": [...]}`.

### Input step

- `type: input` with `fields: [Field, ...]` (at least one) and no prompt/run/agent. Not allowed in a
  parallel group (like gates). Cannot be an `on_send_back` source; it can be a target.
- Graph: an interrupt `{"kind": "input", "step": id}`, the same way a gate interrupts. The run shows a Your
  turn card titled with the step name; fields drawn as on the Start form, prefilled with the default or the
  previous answer (after a send-back), with Submit. Decision `submit` carries `values`; the server validates
  them like start inputs (files picked through `/api/pick-files`, copied into the same run folder).
- Answers merge into the run's values in `RunState.values` (checkpointed) and are also stored as an
  `input` event for history.
- New ask kind `input` with decision `submit`, added to `DECISIONS`.

### Values in prompts

Every agent and action step prompt starts with:

```
Run: <title>
Inputs:
- Jira ticket: ABC-123
- Links: https://..., https://...
- Docs (read-only copies): C:\Users\...\.workbench\runs\42\inputs\spec.pdf
- Review depth: Medium

<step prompt>
```

Only fields with values are listed, in pipeline order (start inputs, then input steps in step order).
Labels come from the field; when two fields share a label, the id is shown in brackets.

### Read access to the copies

- Claude Code: the run's `inputs` folder is added to `add_dirs` and treated by the folder guard as a
  read-only folder for every step of that run, with no prompt.
- Codex: passed with `--add-dir` only if Codex supports read-only extra dirs; otherwise its sandbox can
  already read the disk, so the path in the prompt is enough. Copilot: `--add-dir` (it can read and write
  there; documented, as for other folders).

### Question cards (AskUserQuestion)

- In the Claude provider's permission path, `AskUserQuestion` becomes a `QuestionAsk(questions)` instead of
  a `PermissionAsk`. The PreToolUse hook answers "ask" for it, so a settings allow rule can't skip the card.
- New ask kind `question`, decisions `answer` / `skip`. The payload is the tool's `questions` list
  (question, header, options with label/description, multiSelect).
- Card: each question with its header chip, options as radio buttons (checkboxes when multiSelect) showing
  the description under each label, the first option marked "(Recommended)" only if its label says so,
  and an Other text box. Submit needs one answer per question.
- `answer`: the provider returns allow with `updated_input = {**input, "answers": {question: label}}`
  (multi-select labels joined with ", "; Other sends the typed text). `skip`: deny with the message "The
  user skipped this question. Go on with your recommended option and say which one you picked."
- Codex and Copilot steps are unchanged; the README already says they can't ask.

### Station kinds

The line color stays the line's color. The kind shows through shape and a small glyph:

| Kind | Map shape | Glyph |
|---|---|---|
| agent | circle | number only (as now) |
| check | circle | `$` |
| action | circle | arrow |
| gate | pill (as now) | number |
| input | rounded square | form lines |

The label under each station gets the kind as its sub line when nothing else is there ("Input", "Gate",
"Check"). While an agent step waits on a question its station shows the waiting state the gate uses, and
the station card says "Asking you a question". The station card and step panel show the kind name.

### Editor

- Inspector: a fifth kind, Input, with a field list: add, remove, reorder, and for each field id, label,
  kind, required, help, and options (one per line; the first is recommended) for choice kinds.
- A "Run inputs" panel for the pipeline-level `inputs:` with the same field list editor.
- YAML round-trip keeps `inputs:` and `fields:`; `save_pipeline` dumps them.

### SDLC pipeline (broker-buddy `.claude/pipelines/sdlc.yaml`)

- `inputs`: Jira ticket (text), Confluence pages and links (links), Documents (files), Request
  (longtext, "Describe it if there's no ticket"). None required.
- Intake prompt reads those values instead of guessing from the title.
- A `review-depth` input step before Review: choice Medium / Low / High / Skip, Medium first. The Review
  prompt uses that depth and doesn't ask.
- Design keeps "Decisions to confirm" in the spec, but may now ask with `AskUserQuestion`, which shows as
  a question card.

### Skills in agent steps

Claude Code steps run with `setting_sources=["user", "project", "local"]`, so user and project skills,
CLAUDE.md, rules and hooks load, and prompts like `/branch-review` work. Plugin skills (superpowers,
ponytail) come through the user settings; the plan includes a live check that a step can invoke one.
Codex and Copilot steps can't use Claude skills.

## Settled after the builder check (Claude's calls)

1. **Run again** keeps the start inputs: files are copied again from the old run's `inputs` folder into the
   new run's folder. Input steps ask again.
2. **Where values live.** Start inputs: `runs.inputs`. Input-step answers: `RunState.values`, a dict merged
   with a replace-per-key reducer. Prompts are built from both. A re-submitted field replaces its value; for
   files, the earlier copies of that field are deleted. A step that runs before the input step, or next to
   it, sees whatever values exist when it starts (none on the first pass).
3. **AskUserQuestion live check comes first.** The first task proves that `updated_input` with `answers`
   reaches the agent as the tool result, and that the hook's "ask" beats an allow rule. Fallback if
   `answers` is ignored: deny with the message "The user answered: <question>: <answer>; ..." so the agent
   still gets the answer as text.
4. **Restart.** A question card is live like a permission ask (`LIVE_KINDS`). After a restart the step runs
   again from its checkpoint and the agent asks again.
5. **Parallel steps** each get their own card, like permission asks today.
6. **File paths are trusted only from the picker.** The server keeps an in-memory set of paths returned by
   `/api/pick-files` this session; start and submit refuse any other path (422). A run's `inputs` folder is
   removed when the run is deleted.
7. **A send-back onto an input step** resets the later stations, as for any other target, and the card
   comes back prefilled.
8. **A `default` on a `files` or `links` field** is rejected when the pipeline loads.

## Left to the builder

- Component and file layout in the web app, CSS details, and the exact glyph drawings.
- Whether field rendering is one shared React component used by the Start form, the input card and the
  question card (expected).
- Migration code style for the new `runs.inputs` column.
- Exact 422 error wording.
