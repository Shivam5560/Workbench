"""The StepRunner the graph calls: agent/action steps through a provider, checks as a command."""
from __future__ import annotations

import asyncio
import os
import re
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from langgraph.types import interrupt

from workbench import limits, machines, report
from workbench.engine.state import RunState
from workbench.inputs import inputs_dir, prompt_head
from workbench.linked import LinkedFolder, fenced, linked_folders, set_access, step_folders
from workbench.pipeline import DEFAULT_TRIES, Step, all_fields, flat_steps, handoff, handoff_sources, is_referenced, render_outputs, step_prompt
from workbench.procs import kill_tree
from workbench.providers.base import FolderAsk, PermissionAsk, QuestionAsk, StepRequest
from workbench.settings_local import add_allow

if TYPE_CHECKING:
    from workbench.engine.runner import Runner

BUDGET_RAISE_USD = 5.0
DECIDER = "haiku"  # answers a step's `when_ask`
DECIDE_S = 120
FRESH_FIX = "Couldn't continue its earlier session, so it starts a new one with the check's output."
FRESH_NOTE = "Couldn't continue its earlier session, so it starts a new one with the note."
# A fix round or send-back resumes the step's session only while that is cheap. Every call of a resumed session
# re-reads all of it, and a cache older than an hour is written again at twice the input price. Run 2 (sdlc,
# 2026-12-11) resumed a 295k build session after a 7-hour limit pause: $1.14 to re-write its cache, then 27 calls
# of about 270k each, $3.04 for the round. A new session re-reads only the files the fix needs.
RESUME_MAX = 100_000  # tokens: above this, re-reading the needed files costs less than carrying the session
CACHE_COLD_S = 55 * 60  # Claude Code caches for an hour; keep a margin for the call itself
FRESH_LEAN = "Its earlier session is {why}, so it starts a new one with {what} and its own hand-off."
FRESH_ASK = ("You are not in your earlier session: your work so far is in the files. Read only what the items "
             "above need.")
LIMIT_SLACK_S = 60  # after a plan limit resets: how long to wait before carrying on by itself
LIMIT_GO_ON = ("Your plan's usage limit stopped you part-way through this step. It is available again: "
               "carry on from where you stopped and finish the step.")
OUTPUT_LIMIT = 20000  # characters of a step's output kept for later prompts
FIX_TAIL = 8000  # characters of a failed check's output sent back to its on_fail step


REPORT_REF = re.compile(r"\{\{\s*report\s*\}\}")
HANDOFF_ASK = ("A later step reads your reply. End it with a section headed `## Handoff` holding only what that step "
               "needs: decisions, file paths, open questions, in under 300 words. Only that section is passed on.")


class StepFailed(Exception):
    pass


class Steps:
    def __init__(self, runner: Runner):
        self.runner = runner

    async def agent(self, step: Step, state: RunState) -> dict:
        R = self.runner
        run = R._runs[state["run_id"]]
        await run.may_run.wait()  # pause holds the next agent step here
        row = R.store.get_run(run.id)
        if row.cost_usd >= row.budget_usd:
            # an interrupt, not a bare future, so a restart re-opens it from the checkpoint
            if interrupt({"kind": "budget", "step": step.id}) != "raise":
                raise StepFailed(f"{step.id}: budget not raised")
            R.store.set_budget(run.id, row.budget_usd + BUDGET_RAISE_USD)
            row = R.store.get_run(run.id)
        stale = R.asks.find(run.id, "budget", step.id)  # e.g. a parallel sibling's raise already covered this step
        if stale:
            R._expire(run, stale[0])
        R._step(run, step.id, "run")
        # a step is a fresh session unless it says `session: continue`; the title and the run's values name the task
        values = {**row.inputs, **(state.get("values") or {})}
        body = step_prompt(step, run.project / row.pipeline_file)
        if REPORT_REF.search(body):  # the run report so far, e.g. for a pull request or a ticket
            md = (await asyncio.to_thread(report.render, R.store, R.snapshot(run.id)))[0]  # git runs off the loop
            body = REPORT_REF.sub(lambda _: md, body)
        body, missing = render_outputs(body, run.outputs)
        for ref in missing:
            R._emit(run.id, "text", step.id, {"text": f"{ref} has no output yet, so this step runs without it."})
        # long values go to files, so the head stays short enough to repeat; a continuing step still needs the
        # values that input steps added since its session started
        prompt = prompt_head(row.title, all_fields(run.pipeline), values, inputs_dir(R.store.home, run.id)) + "\n\n" + body
        if state["note"]:
            prompt += f"\n\nNote from review: {state['note']}"
        if state.get("fix_from"):
            prompt += "\n\n" + self._fix_note(run, state)
        if is_referenced(run.pipeline, step.id, run.project / row.pipeline_file):  # a short hand-off, not the whole reply
            prompt += "\n\n" + HANDOFF_ASK
        R.store.append_transcript(run.id, step.id, {"ts": time.time(), "kind": "prompt", "text": prompt})
        asked = prompt
        every = linked_folders(R.store, run.project)
        folders, missing = step_folders(every, step.linked_folders)  # D16: main folder
        d = inputs_dir(R.store.home, run.id)
        if d.exists():  # the run's copied files, read only
            folders.append(LinkedFolder(d.resolve(), str(d.resolve()), "read", "Run inputs"))
        for name in missing:  # a teammate's pipeline may name a folder this machine has not linked
            R._emit(run.id, "text", step.id,
                    {"text": f"Linked folder {name} is not set up in project settings, so this step runs without it."})
        resume = run.resume.pop(step.id, None)
        fixing = resume is None and state.get("fixing") == step.id
        if fixing:  # sent a failed check's output: it remembers its work
            resume = state["sessions"].get(step.id) or run.sessions.get(step.id)
        noted = resume is None and not fixing and bool(state["note"])
        if noted:  # sent back from a gate, or an iteration: a step that ran before continues its own session
            resume = state["sessions"].get(step.id)
        why = (fixing or noted) and resume and self._too_costly(run, step.id, resume)
        if why:
            resume = None
            R.store.append_transcript(run.id, step.id, {"ts": time.time(), "kind": "text", "text": FRESH_LEAN.format(
                why=why, what="the check's output" if fixing else "the note")})
            own = run.outputs.get(step.id)
            prompt += f"\n\n{FRESH_ASK}" + (f"\n\nYour hand-off from the last round:\n{handoff(own)}" if own else "")
        if resume is None and step.session == "continue" and not why:
            resume = R.session_before(run, step)
            if resume:  # known from the start: a follow-up elsewhere must see the session is busy
                R._session(run, step.id, resume)
        if resume is None and step.session == "handoff":  # a new session that gets only the earlier step's summary
            src = next((x for x in handoff_sources(run.pipeline, step)
                        if x.id in run.outputs and run.status.get(x.id) == "done"), None)
            if src:
                prompt += f"\n\nHand-off from {src.name}:\n{handoff(run.outputs[src.id])}"
        if prompt != asked:  # the transcript shows what the agent got
            R.store.append_transcript(run.id, step.id, {"ts": time.time(), "kind": "prompt", "text": prompt})
        req = StepRequest(run.id, step.id, prompt, run.cwd, folders, resume, row.budget_usd - row.cost_usd,
                          fenced(every, folders), step.model, step.effort, step.context or run.pipeline.context)
        run.running.add(step.id)
        agent = step.agent or run.pipeline.agent
        try:
            while True:
                res = await R._provider(run, step.id).run_step(req, R._mirror(run, step.id), self._asker(run, step.id))
                if (fixing or noted) and resume and res.no_turn and not run.stopping:  # the old session can't go on: the note is enough
                    fixing = noted = False
                    R._usage(run, step.id, res)
                    R.store.append_transcript(run.id, step.id, {"ts": time.time(), "kind": "text",
                                                                "text": FRESH_FIX if state.get("fix_from") else FRESH_NOTE})
                    res = await R._provider(run, step.id).run_step(replace(req, resume_session=None),
                                                                   R._mirror(run, step.id), self._asker(run, step.id))
                limit = None if res.ok or run.stopping else limits.hit(agent, res.error)
                if limit is None:
                    break
                # a used-up plan limit pauses the run instead of failing it; the step carries on in its own session
                R._usage(run, step.id, res)
                if res.session_id:
                    R._session(run, step.id, res.session_id)
                await self._limit_pause(run, step.id, limit)
                if run.stopping:
                    raise asyncio.CancelledError()
                if res.session_id or req.resume_session:
                    req = replace(req, resume_session=res.session_id or req.resume_session, prompt=LIMIT_GO_ON)
        finally:
            run.running.discard(step.id)
        if run.held.pop(step.id, None):  # the step ended right after your answer, before it could hear the message
            R._emit(run.id, "undelivered", step.id,
                    {"message": f"{step.name} finished before your message reached it. Open the station to ask it as a follow-up."})
        R._usage(run, step.id, res)
        if res.session_id:
            R._session(run, step.id, res.session_id)
        if not res.ok and run.stopping:  # cut short by Stop: the run ends as stopped, this step is not a failure
            raise asyncio.CancelledError()
        if not res.ok:
            R._step(run, step.id, "failed")
            raise StepFailed(f"{step.id}: {limits.explain(step.agent or run.pipeline.agent, res.error) or 'failed'}")
        self._output(run, step.id, res.summary)
        R._step(run, step.id, "done")
        return {"sessions": {step.id: res.session_id}} if res.session_id else {}

    async def _limit_pause(self, run, step_id: str, limit: dict) -> None:
        """Pauses the run until you resume it, or by itself a minute after the limit resets."""
        R = self.runner
        at = limit.get("resets_at")
        auto = f" It carries on by itself at {time.strftime('%H:%M', time.localtime(at + LIMIT_SLACK_S))}." if at else ""
        R._emit(run.id, "limit", step_id, {"message": limit["message"] + auto + " Or press Resume to try now.",
                                           "resets_at": at})
        R.store.append_transcript(run.id, step_id, {"ts": time.time(), "kind": "text", "text": limit["message"] + auto})
        run.may_run.clear()
        R._run_status(run.id, "paused")
        try:
            await asyncio.wait_for(run.may_run.wait(), max(at + LIMIT_SLACK_S - time.time(), 1) if at else None)
        except asyncio.TimeoutError:
            run.may_run.set()
            R._refresh(run)

    def _output(self, run, step_id: str, text: str) -> None:
        e = self.runner._emit(run.id, "output", step_id, {"text": text[-OUTPUT_LIMIT:]})
        run.outputs[step_id] = e.data["text"]  # the stored copy: redacted, as after a restart

    def _asker(self, run, step_id: str):
        R = self.runner

        async def ask(pa: PermissionAsk | FolderAsk | QuestionAsk):
            if isinstance(pa, QuestionAsk):
                kind, payload = "question", {"questions": pa.questions}
            elif isinstance(pa, FolderAsk):
                f = pa.folder
                kind, payload = "folder", {"path": f.shown, "name": f.name, "write": pa.write, "tool": pa.tool,
                                           "source": f.source, "quote": f.quote}
            else:
                kind, payload = "permission", {"tool": pa.tool, "input": pa.input, "rule": pa.rule}
            ask_id, fut = R._open_ask(run, kind, step_id, payload)
            R._step(run, step_id, "ask")
            R._refresh(run)
            try:
                decision, extra = await fut
            finally:  # cancelled (stop): the card must not stay open
                if R.asks.is_open(ask_id):
                    R._expire(run, ask_id)
            if isinstance(pa, QuestionAsk):
                R._step(run, step_id, "run")
                R._refresh(run)
                return extra if decision == "answer" else None
            if decision == "always" and isinstance(pa, FolderAsk):
                set_access(R.store, run.project, run.project / pa.folder.path,  # this machine only
                           "rw" if pa.write else "read")
            elif decision == "always":
                add_allow(run.project, pa.rule)  # the original project keeps the rule
                if run.cwd != run.project:  # a worktree slot: Claude runs there and reads its own settings
                    add_allow(run.cwd, pa.rule)
            R._step(run, step_id, "run")
            R._refresh(run)
            return decision

        return ask

    async def check(self, step: Step, state: RunState) -> tuple[int, str]:
        R = self.runner
        run = R._runs[state["run_id"]]
        R._step(run, step.id, "run")
        # step.run is the pipeline author's own command line, run as written (not interpolated)
        code, output = await (self._there(run, step) if step.machine else self._here(run, step))
        where = {"machine": step.machine} if step.machine else {}
        R.store.append_transcript(run.id, step.id, {"ts": time.time(), "kind": "check", "run": step.run, "exit": code,
                                                    "output": output[-20000:], **where})
        meta = f"exit {code}" + (f" on {step.machine}" if step.machine else "")
        R._emit(run.id, "tool", step.id, {"verb": "Ran", "target": step.run, "meta": meta, "diff": None})
        self._output(run, step.id, output)
        R._step(run, step.id, "done" if code == 0 else "failed")
        return code, output

    async def wanted(self, step: Step, state: RunState) -> bool:
        """Whether the step is needed: its `when` command, or a small agent answering `when_ask`. A skipped step
        starts no session of its own."""
        R = self.runner
        run = R._runs[state["run_id"]]
        key = (step.id, state.get("rework"), tuple(sorted((state.get("tries") or {}).items())))
        if key in run.decided:
            return run.decided[key]
        await run.may_run.wait()
        if step.when:
            code, _ = await self._here(run, step.model_copy(update={"run": step.when}))
            yes, why = not code, f"`{step.when}` exited {code}."
        else:
            yes, why = await self._decide(run, step, state)
        R._emit(run.id, "text", step.id, {"text": f"{step.name} {'needed' if yes else 'skipped'}: {why}"})
        if not yes:
            R._step(run, step.id, "skipped")
        run.decided[key] = yes
        return yes

    async def _decide(self, run, step: Step, state: RunState) -> tuple[bool, str]:
        """Ask a small agent the step's yes/no question. It works in an empty folder, so it can't touch the project.
        No clear answer means the step runs: doing unneeded work is safer than leaving needed work out."""
        R = self.runner
        row = R.store.get_run(run.id)
        values = {**row.inputs, **(state.get("values") or {})}
        question, _ = render_outputs(step.when_ask, run.outputs)
        prompt = (prompt_head(row.title, all_fields(run.pipeline), values) + "\n\n"
                  "Decide whether one step of this pipeline is needed. Use no tools: answer from what is above and "
                  f"below.\n\n{question}\n\nReply with YES or NO as the first word, then one sentence saying why.")
        claude = (step.agent or run.pipeline.agent) == "claude-code"

        async def ignore(event) -> None:
            pass

        async def refuse(ask):
            return None if isinstance(ask, QuestionAsk) else "deny"

        R._step(run, step.id, "run")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as empty:
            req = StepRequest(run.id, step.id, prompt, Path(empty), [], None,
                              max(0.01, min(0.5, row.budget_usd - row.cost_usd)),
                              model=DECIDER if claude else None, effort="high" if claude else None, context="lean")
            try:
                res = await asyncio.wait_for(R._provider(run, step.id).run_step(req, ignore, refuse), DECIDE_S)
            except asyncio.TimeoutError:
                await R._provider(run, step.id).cancel(run.id, step.id)
                return True, "the decider took too long, so the step runs."
        R._usage(run, step.id, res)
        first = res.summary.strip().lstrip("*# ").split(None, 1) if res.ok else []
        word = first[0].strip(".,:;!*").upper() if first else ""
        if word not in ("YES", "NO"):
            return True, "the decider gave no clear answer, so the step runs."
        return word == "YES", first[1].lstrip("*:,.- ").strip() if len(first) > 1 else word

    async def handoff(self, block: list[Step], state: RunState) -> dict:
        """A teammate does these steps on their computer (handoff.Hub)."""
        run = self.runner._runs[state["run_id"]]
        await run.may_run.wait()
        return await self.runner.shared.handoff(run, block, state)

    def _too_costly(self, run, step_id: str, session: str) -> str | None:
        """Why resuming this session would cost more than a new one, from its last recorded usage; None if it
        wouldn't or nothing was recorded. The session may have grown in a later step that continued it, or in the
        run an iteration or re-run carried it from."""
        store, rid = self.runner.store, run.id
        while rid:
            for e in reversed(store.events(rid)):
                c = e.data.get("context") if e.kind == "usage" else None
                if c and (e.data.get("session") == session or (e.data.get("session") is None and e.step_id == step_id)):
                    size = c.get("last", c.get("peak", 0))
                    if size > RESUME_MAX:
                        return f"{size // 1000}k tokens"
                    if time.time() - e.ts > CACHE_COLD_S:
                        return "past its cache's hour"
                    return None
            rid = store.get_run(rid).from_run
        return None

    def _fix_note(self, run, state: RunState) -> str:
        c = next(s for s in flat_steps(run.pipeline) if s.id == state["fix_from"])
        out = run.outputs.get(c.id, "")[-FIX_TAIL:]
        return (f'The check "{c.run}" failed (exit {state.get("fix_code")}, try {state["tries"][c.id]} of '
                f"{c.max_attempts or DEFAULT_TRIES}). End of its output:\n```\n{out}\n```")

    async def sent_to_fix(self, step: Step, state: RunState, target: str, attempt: int, ids: list[str]) -> None:
        R = self.runner
        run = R._runs[state["run_id"]]
        name = next(s.name for s in flat_steps(run.pipeline) if s.id == target)
        R._emit(run.id, "text", step.id, {"text": f"{step.name} failed (try {attempt} of "
                                                  f"{step.max_attempts or DEFAULT_TRIES}). Sent to {name} with its output."})
        for sid in ids:
            R._step(run, sid, "wait")

    async def _here(self, run, step: Step) -> tuple[int, str]:
        proc = await asyncio.create_subprocess_shell(
            step.run, cwd=run.cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            start_new_session=os.name != "nt")
        try:
            out, _ = await proc.communicate()
        except asyncio.CancelledError:
            kill_tree(proc)
            raise
        return proc.returncode, out.decode(errors="replace")

    async def _there(self, run, step: Step) -> tuple[int, str]:
        """The check on another machine. A machine that can't be used fails the step; it never runs here."""
        R = self.runner
        m = machines.all_machines(R.store).get(step.machine)
        if m is None:
            return 125, f"The machine {step.machine!r} is not set up on this computer. Add it in Project settings."

        async def sent(n: int) -> None:
            note = {"verb": "Sent", "target": f"{n} files to {m.name}"}
            R.store.append_transcript(run.id, step.id, {"ts": time.time(), "kind": "tool", **note})
            R._emit(run.id, "tool", step.id, {**note, "meta": None, "diff": None})

        try:
            code, output, left = await machines.run_check(m, run.cwd, step.run, sent)
        except machines.MachineError as e:
            return 255, str(e)
        if left:
            output += f"\nNot sent (secret file names): {', '.join(left)}\n"
        return code, output
