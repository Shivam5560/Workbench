"""Drives runs: one asyncio task per run, asks for the run owner, queue per slot, restart recovery."""
from __future__ import annotations

import asyncio
import logging
import shutil
import time
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import aiosqlite
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command
from langsmith import tracing_context

from workbench import machines, placement, usage
from workbench.bus import EventBus
from workbench.engine.asks import DECISIONS, LIVE_KINDS, AskRegistry
from workbench.engine.graph import compile_pipeline, config_for
from workbench.engine.state import initial_state
from workbench.engine.steps import Steps
from workbench.inputs import RUN_LIMIT, InputError, check_values, copy_files, inputs_dir
from workbench.linked import fenced, linked_folders
from workbench.pipeline import (AGENT_LABELS, AgentName, Parallel, Pipeline, field_json, flat_steps, groups,
                                load_pipeline, rework_range, station_numbers)
from workbench.providers.base import AgentEvent, Provider, StepResult
from workbench.slots import SlotLocks, ensure_slot, plan_slot
from workbench.store import Actor, Event, RunStatus, Store

_ENDED = ("done", "failed", "stopped")
ITERATE_NOTE = ("Run {run} finished, then testing it found more to do:\n{note}\n"
                "This is another round of the same work. Build on what is already there: the same branch and pull "
                "request, a new commit, a new comment rather than repeating an earlier one.")
PICKUP_NOTE = ("Run {run} stopped before it finished ({why}). This run picks up where it stopped: its work is "
               "already on this branch, and a step that ran there continues its own session. Check what is already "
               "done and finish the rest; don't redo or undo it.")
_FAILED = object()  # _await_answer: end the run failed without resuming the graph (the interrupt stays for resume_from)


@dataclass
class _Fold:
    """What a run's events add up to, so far as `seq`."""
    seq: int = 0
    status: dict[str, str] = field(default_factory=dict)
    start: dict[str, float] = field(default_factory=dict)
    end: dict[str, float] = field(default_factory=dict)
    cost: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    carried: dict[str, int] = field(default_factory=dict)  # step -> the run it was carried from (a re-run)
    context: dict[str, dict] = field(default_factory=dict)  # step -> what filled its context
    shared: dict[str, dict] = field(default_factory=dict)  # step -> its review or hand-off (handoff.py)


@dataclass
class _Run:
    id: int
    project: Path
    pipeline: Pipeline
    cwd: Path
    slot_key: str
    graph: Any
    status: dict[str, str] = field(default_factory=dict)  # latest step_status per step; missing = wait
    sessions: dict[str, str] = field(default_factory=dict)  # latest session per step
    outputs: dict[str, str] = field(default_factory=dict)  # latest output per step, for {{ id.output }}
    values: dict = field(default_factory=dict)  # input-step answers so far (a re-run's carried ones seed its state)
    running: set[str] = field(default_factory=set)  # steps inside a provider call
    resume: dict[str, str] = field(default_factory=dict)  # step -> session to resume (after restart)
    may_run: asyncio.Event = field(default_factory=asyncio.Event)  # cleared = paused
    task: asyncio.Task | None = None
    ended: bool = False
    stopping: bool = False  # Stop pressed: a step cut short is stopped, not failed
    held: dict[str, list[str]] = field(default_factory=dict)  # messages waiting until you answer the step's ask
    decided: dict = field(default_factory=dict)  # (step, round) -> its `when`/`when_ask` answer, asked once a round
    note: str | None = None  # an iteration's findings: every step it runs sees them and continues its own session
    handed: str | None = None  # a teammate handed this run's steps over: their request id (handoff.py)


class Runner:
    def __init__(self, store: Store, providers: dict[AgentName, Provider], locks: SlotLocks, bus: EventBus,
                 checkpoint_path: Path):
        self.store, self.providers, self.locks, self.bus = store, providers, locks, bus
        self.checkpoint_path = Path(checkpoint_path)
        self.asks = AskRegistry()
        self._steps = Steps(self)
        self._runs: dict[int, _Run] = {}
        self._folds: dict[int, _Fold] = {}
        self._tasks: set[asyncio.Task] = set()  # fire-and-forget launches, referenced so they are not collected
        self.picked: set[str] = set()  # resolved paths the file dialog returned this session
        self._conn: aiosqlite.Connection | None = None
        self._saver: AsyncSqliteSaver | None = None
        self.shared = None  # handoff.Hub: reviews and hand-offs between teammates

    # ---- public API ----

    async def start(self, project: Path, pipeline_file: str, title: str, branch: str | None,
                    budget_usd: float = 5.0, inputs: dict | None = None, carry: tuple[int, str] | None = None,
                    note: str | None = None, switch: str | None = None, handed: dict | None = None) -> int:
        """switch: run on `branch` checked out in the project folder itself (placement.switch_here's choices).
        carry: (source run, step) for a re-run: the steps before that step's group are carried, not run.
        note: an iteration's findings (with carry): the steps that run again see them and continue their sessions."""
        project = Path(project).resolve()
        p = load_pipeline(project / pipeline_file)  # refuse a broken pipeline before creating the run
        for name in {s.agent or p.agent for s in flat_steps(p) if s.type in ("agent", "action")}:
            prov = self.providers.get(name)  # an agent not wired, or not installed, fails before any paid step runs
            if prov is None:
                raise ValueError(f"{name} is not set up yet")
            ok, why = prov.available()
            if not ok:
                raise ValueError(f"{AGENT_LABELS[name]} not found: {why}")
        have = machines.all_machines(self.store)
        for s in flat_steps(p):  # a check must never quietly run here when it names another machine
            if s.machine and s.machine not in have:
                raise ValueError(f"The machine {s.machine!r} (step {s.name}) is not set up on this computer. "
                                 "Add it in Project settings.")
        carried = self._carried(p, *carry) if carry else []
        if handed:  # a teammate's run: their values were checked on their computer; files stay there
            have = {s.id for s in flat_steps(p)}
            if not handed["steps"] or any(x not in have for x in handed["steps"]):
                raise ValueError("The pipeline on that branch doesn't have the handed steps.")
            files = {f.id for f in p.inputs if f.kind == "files"}
            clean = {k: v for k, v in (inputs or {}).items() if k not in files}
        else:
            clean = check_values(p.inputs, inputs or {}, self.picked)
        if switch:
            await self._switch(project, branch, switch)
        slot = plan_slot(project, branch)
        span = (None, handed["steps"][0], handed["steps"][-1]) if handed else (*(carry or (None, None)), None)
        rid = self.store.create_run(project, pipeline_file, title, slot.key, slot.branch, budget_usd, *span)
        if carry:
            self._carry(rid, carry[0], carried, note)
        if handed:
            self._carry_handed(rid, p, handed)
        d = inputs_dir(self.store.home, rid)
        try:
            self.store.set_inputs(rid, await asyncio.to_thread(copy_files, p.inputs, clean, d))
        except OSError as e:  # no ghost run that recover() would launch without its inputs
            self.store.delete_run(rid)
            shutil.rmtree(d.parent, ignore_errors=True)
            field = next((f.id for f in p.inputs if f.kind == "files" and f.id in clean), "")
            raise InputError(field, f"could not copy the files: {e.strerror or e}") from e
        if self.locks.acquire(slot.key, rid):
            self._emit(rid, "run_status", None, {"status": "queued"})
        else:  # launched in the background: making a branch worktree can take long, and the page opens at once
            self._spawn(self._launch(rid))
        return rid

    async def _switch(self, project: Path, branch: str | None, changes: str) -> None:
        if not branch:
            raise ValueError("Name the branch to switch this folder to.")
        if plan_slot(project, branch).worktree:  # the folder is on another branch now
            busy = next((r for r in self.store.active_runs()
                         if r.project_path == str(project) and not plan_slot(project, r.branch).worktree), None)
            if busy:
                raise ValueError(f"Run {busy.id} is using this folder. Choose a worktree, or wait until it finishes.")
        await asyncio.to_thread(placement.switch_here, project, branch, changes)

    def _spawn(self, coro) -> None:
        t = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(t)  # referenced so it is not collected
        t.add_done_callback(self._tasks.discard)

    async def answer(self, run_id: int, ask_id: str, decision: str, note: str | None = None,
                     values: dict | None = None, by: str | None = None) -> None:
        """by: the teammate who reviewed a gate (handoff.py); None is you."""
        a = self.asks.get(ask_id)
        if a["run_id"] != run_id:
            raise KeyError(ask_id)
        if decision not in DECISIONS[a["kind"]]:
            raise ValueError(f"{a['kind']} ask: decision must be one of {DECISIONS[a['kind']]}, got {decision!r}")
        r = self._runs[run_id]
        order = flat_steps(r.pipeline)
        reset: list[str] = []
        if a["kind"] == "gate" and decision == "send_back":
            target = next(s for s in order if s.id == a["step_id"]).on_send_back
            if not target:
                raise ValueError("this gate has nowhere to send the work back to")
            reset = rework_range(r.pipeline, target)  # the same range the graph resets (graph.gate_node)
        extra = note
        if a["kind"] == "question" and decision == "answer":  # a ValueError leaves the ask open
            qs = [q["question"] for q in a["payload"]["questions"]]
            if not isinstance(values, dict) or set(values) != set(qs) or not all(
                    isinstance(v, str) and v.strip() for v in values.values()):
                raise ValueError("answer every question, with no extras")
            extra = values
        if a["kind"] == "input":  # InputError (a ValueError) leaves the ask open
            step = next(s for s in order if s.id == a["step_id"])
            extra = await asyncio.to_thread(self._take_values, run_id, step, a["payload"].get("values") or {},
                                            values or {})
            self._emit(run_id, "input", step.id, {"values": extra})
        self._emit(run_id, "answer", a["step_id"],
                   {"ask_id": ask_id, "decision": decision, "note": note, "values": extra if a["kind"] == "input"
                    else values, **({"by": by} if by else {})}, "workbench" if by else "you")
        self.asks.resolve(ask_id, (decision, extra))
        if a["kind"] == "gate":
            for sid in reset or [a["step_id"]]:
                self._step(r, sid, "done" if decision == "approve" else "wait")
        elif a["kind"] == "input":
            self._step(r, a["step_id"], "done")
        self._refresh(r)

    def _take_values(self, run_id: int, step, prior: dict, values: dict) -> dict:
        """Check an input step's answer, copy its files in, drop the step's earlier copies."""
        d = inputs_dir(self.store.home, run_id)
        own = d.resolve()
        old = {str(Path(x).resolve()) for f in step.fields if f.kind == "files" for x in prior.get(f.id) or []}
        old = {x for x in old if Path(x).is_relative_to(own)}  # never delete outside the run's folder
        files = [p for p in d.rglob("*") if p.is_file()] if d.is_dir() else []
        used = sum(p.stat().st_size for p in files if str(p.resolve()) not in old)
        clean = check_values(step.fields, values, self.picked | old, RUN_LIMIT - used)
        # copy before deleting: a re-picked earlier copy is its own source
        copied = copy_files(step.fields, clean, d)
        for x in old:
            Path(x).unlink(missing_ok=True)
        return {f.id: copied.get(f.id) for f in step.fields}  # None = cleared; replaces the old value

    async def message(self, run_id: int, step_id: str, text: str, to: str | None = None) -> None:
        """`to`: a running subagent's name. Nothing can write to a subagent directly, so the main agent is asked
        to forward it with SendMessage."""
        r = self._runs.get(run_id)
        if r is None or step_id not in r.running:
            raise ValueError("step is not running")
        self.store.append_transcript(run_id, step_id, {"ts": time.time(), "kind": "prompt", "text": text, "steer": True,
                                                       **({"to": to} if to else {})})
        shown = {"text": text, **({"to": to} if to else {})}
        if to:
            text = (f'For your running subagent "{to}": {text}\n'
                    "Forward this to it with SendMessage if you can; otherwise act on it once it finishes.")
        if self._asking(r, step_id):  # never cancel a question or permission you have not answered: hold the message
            r.held.setdefault(step_id, []).append(text)
            self._emit(run_id, "message", step_id, {**shown, "held": True}, "you")
            return
        self._emit(run_id, "message", step_id, shown, "you")
        await self._provider(r, step_id).steer(run_id, step_id, text)

    async def stop_subagent(self, run_id: int, step_id: str, task_id: str) -> None:
        r = self._runs.get(run_id)
        if r is None or step_id not in r.running:
            raise ValueError("step is not running")
        stop = getattr(self._provider(r, step_id), "stop_subagent", None)
        if stop is None:
            raise ValueError("this agent has no subagents to stop")
        await stop(run_id, step_id, task_id)

    def _asking(self, r: _Run, step_id: str) -> bool:
        return any(a["kind"] in LIVE_KINDS and a["step_id"] == step_id for a in self.asks.pending(r.id))

    def _release_held(self, r: _Run, step_id: str) -> None:
        """The agent has your answer and is moving again: deliver what was held, as one steer.
        Sent from its own task: steering waits on the SDK's interrupt, which the event loop calling us must answer."""
        texts = r.held.pop(step_id, None)
        if not texts or step_id not in r.running:
            return
        self._emit(r.id, "delivered", step_id, {"count": len(texts)})
        t = asyncio.create_task(self._provider(r, step_id).steer(r.id, step_id, "\n\n".join(texts)))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    def session_before(self, r: _Run, step) -> str | None:
        """The session of the nearest earlier step run by the same agent, for `session: continue`."""
        order = flat_steps(r.pipeline)
        agent = step.agent or r.pipeline.agent
        for s in reversed(order[:next(i for i, s in enumerate(order) if s.id == step.id)]):
            if s.type in ("agent", "action") and (s.agent or r.pipeline.agent) == agent and s.id in r.sessions:
                return r.sessions[s.id]
        return None

    async def follow_up(self, run_id: int, step_id: str, text: str) -> None:
        r = self._runs.get(run_id) or await self._open(run_id)
        if r.status.get(step_id) != "done":
            raise ValueError("step is not finished")
        sid = r.sessions.get(step_id)
        if not sid:
            raise ValueError("step has no session to follow up")
        if any(r.sessions.get(s) == sid for s in r.running):
            raise ValueError("A later step is using this session right now. Ask when it finishes.")
        self._emit(run_id, "message", step_id, {"text": text}, "you")
        self.store.append_transcript(run_id, step_id, {"ts": time.time(), "kind": "prompt", "text": text, "steer": True})
        step = next(s for s in flat_steps(r.pipeline) if s.id == step_id)
        res = await self._provider(r, step_id).follow_up(sid, r.cwd, text, self._mirror(r, step_id),
                                                         fenced(linked_folders(self.store, r.project), []),
                                                         model=step.model, effort=step.effort,
                                                         context=step.context or r.pipeline.context)
        self._usage(r, step_id, res)
        if res.session_id:
            self._session(r, step_id, res.session_id)
        self._emit(run_id, "reply", step_id, {"text": res.summary[:500]}, "agent")

    async def pause(self, run_id: int) -> None:
        r = self._live(run_id)
        r.may_run.clear()
        self._run_status(run_id, "paused")

    async def resume(self, run_id: int) -> None:
        r = self._live(run_id)
        r.may_run.set()
        self._refresh(r)

    async def stop(self, run_id: int) -> None:
        row = self.store.get_run(run_id)
        if row.status in _ENDED:
            return
        r = self._runs.get(run_id)
        if r is None or r.task is None:  # still queued
            self.locks.remove(row.slot_key, run_id)
            self._run_status(run_id, "stopped")
            return
        r.stopping = True
        for s in list(r.running):
            await self._provider(r, s).cancel(run_id, s)
        r.task.cancel()
        await asyncio.gather(r.task, return_exceptions=True)
        await self._finish(r, "stopped")

    def resume_station(self, run_id: int) -> dict | None:
        """Where resume_from picks up: the first failed station, else the first one not done."""
        if self.store.get_run(run_id).status != "failed":
            return None
        steps = self.snapshot(run_id)["steps"]
        s = (next((s for s in steps if s["status"] == "failed"), None)
             or next((s for s in steps if s["status"] not in ("done", "skipped")), None))
        return {"id": s["id"], "no": s["no"], "name": s["name"]} if s else None

    async def resume_from(self, run_id: int) -> None:
        row = self.store.get_run(run_id)
        if row.status != "failed":
            raise ValueError("Only a failed run can be resumed.")
        if self.locks.acquire(row.slot_key, run_id):
            self.locks.remove(row.slot_key, run_id)
            raise ValueError("Another run is using this folder or branch. Resume when it finishes.")
        r = None
        try:
            r = await self._open(run_id)
            # a failed agent continues its own session
            r.resume = {s: r.sessions[s] for s, st in r.status.items() if st == "failed" and s in r.sessions}
            # an ended run shows its running steps as wait, so a step re-run on resume must say "run" again
            r.status = {s: "wait" if st in ("run", "ask") else st for s, st in r.status.items()}
            state = await r.graph.aget_state(config_for(run_id))
            checks = [it for it in state.interrupts if it.value["kind"] == "check_failed"]
            if checks:  # answered stop: the interrupt is still pending
                inp = Command(resume={it.id: "retry" for it in checks})
            elif not state.values:  # the launch failed (a re-run keeps its carried steps)
                inp = self._first_state(r)
            elif state.next:  # a node raised: LangGraph re-runs it and keeps its siblings' writes
                inp = None
            else:
                raise ValueError("This run can't be resumed. Run it again instead.")
        except Exception:
            if r:
                r.ended = True
            await self._next_in(row.slot_key)
            raise
        station = self.resume_station(run_id)
        sid = station["id"] if station else None
        self._emit(run_id, "resumed", sid, {"from": sid}, "you")
        self._run_status(run_id, "running")
        r.task = asyncio.create_task(self._drive(r, inp))

    async def run_again(self, run_id: int) -> int:
        row = self.store.get_run(run_id)
        if row.status not in _ENDED:
            raise ValueError("The run is still going.")
        self._pick_own_inputs(run_id, row)
        return await self.start(Path(row.project_path), row.pipeline_file, row.title, row.branch,
                                inputs=row.inputs)

    async def rerun_from(self, run_id: int, step_id: str, note: str | None = None) -> int:
        """A new run of the same pipeline (as the file is now) that starts at step_id's group.
        note: what testing the run found (an iteration): on the same branch, each step continues its session."""
        row = self.store.get_run(run_id)
        if row.status not in _ENDED:
            raise ValueError("The run is still going.")
        if note is not None and not note.strip():
            raise ValueError("Say what testing found, so the agents know what to change.")
        self._pick_own_inputs(run_id, row)
        return await self.start(Path(row.project_path), row.pipeline_file, row.title, row.branch, row.budget_usd,
                                row.inputs, carry=(run_id, step_id), note=note and note.strip())

    def _carried(self, p: Pipeline, src: int, step_id: str) -> list:
        grps = groups(p)
        k = next((k for k, grp in enumerate(grps) if any(s.id == step_id for s in grp)), None)
        if k is None:
            raise ValueError(f"Step {step_id} is not in the pipeline any more.")
        done = self.fold(src).status
        carried = [s for grp in grps[:k] for s in grp]
        for s in carried:
            if done.get(s.id) not in ("done", "skipped"):
                raise ValueError(f"{s.name} did not finish in run {src}, so this run can't start after it.")
        return carried

    def _carry(self, rid: int, src: int, carried: list, note: str | None = None) -> None:
        """Copy each carried step's state into the new run as events: done, its session, output and input values.
        An iteration (note) also gets the sessions of the steps that run again, so each one continues its own."""
        last: dict[tuple[str, str], dict] = {}
        spent: dict[str, dict] = {}  # what each step cost in the run it ran in: shown, not added to this run
        for e in self.store.events(src):
            if e.kind in ("session", "output", "input") and e.step_id:
                last[(e.kind, e.step_id)] = e.data
            elif e.kind == "usage" and e.step_id:
                x = spent.setdefault(e.step_id, {"usd": 0.0, "tokens": 0, "models": []})
                x["usd"] += e.data["usd"]
                x["tokens"] += e.data["tokens"]
                x["models"] = usage.merge(x["models"] + e.data.get("models", []))
        f = self.fold(src)
        for s in carried:
            was = {**spent.get(s.id, {"usd": 0.0, "tokens": 0, "models": []}),
                   "secs": round(f.end[s.id] - f.start[s.id]) if s.id in f.start and s.id in f.end else 0}
            status = "skipped" if f.status.get(s.id) == "skipped" else "done"
            self._emit(rid, "step_status", s.id, {"status": status, "carried_from": src, "carried": was})
            for kind in ("session", "output", "input"):
                if (kind, s.id) in last:
                    self._emit(rid, kind, s.id, last[(kind, s.id)])
        src_row = self.store.get_run(src)
        if not note and src_row.status != "done":  # a failed or stopped run: pick up its work, not start over
            why = next((e.data["message"] for e in reversed(self.store.events(src)) if e.kind == "error"), src_row.status)
            self._emit(rid, "pickup", None, {"from": src, "note": PICKUP_NOTE.format(run=src, why=why)})
        elif note:
            self._emit(rid, "iterate", None, {"from": src, "note": ITERATE_NOTE.format(run=src, note=note)}, "you")
        if note or src_row.status != "done":  # each step that runs again continues its own session, so runs stack
            done = {s.id for s in carried}
            for (kind, sid), data in last.items():
                if kind == "session" and sid not in done:
                    self._emit(rid, "session", sid, data)

    def _carry_handed(self, rid: int, p: Pipeline, h: dict) -> None:
        """A teammate's steps before the handed ones count as done here; their outputs and answers come along."""
        from workbench.handoff import HANDED_NOTE
        order = flat_steps(p)
        have = {s.id for s in order}
        for sid in h["carried"]:
            if sid in have:
                self._emit(rid, "step_status", sid, {"status": "done", "handed_from": h["from_name"]})
        for sid, text in (h.get("outputs") or {}).items():
            if sid in have and sid not in h["steps"]:
                self._emit(rid, "output", sid, {"text": text})
        vals = h.get("values") or {}
        for s in order:
            v = {f.id: vals[f.id] for f in s.fields if f.id in vals}
            if s.id in h["carried"] and v:
                self._emit(rid, "input", s.id, {"values": v})
        note = f" Their note: {h['note']}" if h.get("note") else ""
        self._emit(rid, "handed", None, {"request_id": h["request_id"], "from_name": h["from_name"],
                                         "from_run": h.get("from_run"),
                                         "note": HANDED_NOTE.format(name=h["from_name"], run=h.get("from_run"), note=note)})

    def _pick_own_inputs(self, run_id: int, row) -> None:
        own = inputs_dir(self.store.home, run_id).resolve()
        for v in row.inputs.values():  # its own copies are safe to copy again
            for x in v if isinstance(v, list) else []:
                if isinstance(x, str) and Path(x).resolve().is_relative_to(own):
                    self.picked.add(str(Path(x).resolve()))

    async def recover(self) -> None:
        rows = self.store.active_runs()
        for row in [x for x in rows if x.status != "queued"]:
            self.locks.acquire(row.slot_key, row.id)
            try:
                await self._recover(row)
            except Exception as e:  # one broken run must not block the others
                self._fail_launch(row.id, row.slot_key, e)
        for row in [x for x in rows if x.status == "queued"]:
            if self.locks.acquire(row.slot_key, row.id) == 0:
                await self._launch(row.id)

    def fold(self, run_id: int) -> _Fold:
        """The run's running totals, brought up to date by reading only the events added since last time."""
        f = self._folds.get(run_id)
        if f is None:
            f = self._folds[run_id] = _Fold()
        for e in self.store.events(run_id, f.seq):
            f.seq, s = e.seq, e.step_id
            if e.kind == "step_status":
                st = f.status[s] = e.data["status"]
                if "carried_from" in e.data:
                    f.carried[s] = e.data["carried_from"]
                if "handed_from" in e.data:
                    f.shared[s] = {"kind": "handed", "from_name": e.data["handed_from"]}
                if st == "wait":
                    f.start.pop(s, None)
                    f.end.pop(s, None)
                elif st == "run":
                    f.start.setdefault(s, e.ts)
                    f.end.pop(s, None)
                elif st in ("done", "failed", "skipped"):
                    f.end[s] = e.ts
            elif e.kind == "handoff":
                for x in e.data["steps"]:
                    f.shared[x] = {"kind": "handoff", "to_name": e.data["to_name"], "state": "open", "head": s}
            elif e.kind in ("handoff_progress", "returned") and e.data.get("request_id"):
                for x, v in f.shared.items():
                    if v.get("head") == s:
                        f.shared[x] = {**v, "state": e.data["status"], "progress": e.data.get("progress", v.get("progress"))}
                if e.kind == "returned" and s in f.shared and f.shared[s]["kind"] == "review":
                    f.shared[s] = {**f.shared[s], "state": e.data["status"]}
            elif e.kind == "review":
                f.shared[s] = {"kind": "review", "to_name": e.data["to_name"], "state": "open", "ask_id": e.data["ask_id"]}
            elif e.kind == "answer" and s in f.shared and f.shared[s].get("ask_id") == e.data.get("ask_id"):
                f.shared[s] = {**f.shared[s], "state": "answered", "by": e.data.get("by")}
            elif e.kind == "usage" and s:
                f.cost[s] += e.data["usd"]
                if "context" in e.data:
                    f.context[s] = usage.merge_context(f.context.get(s), e.data["context"])
        return f

    def snapshot(self, run_id: int) -> dict:
        row = self.store.get_run(run_id)
        r = self._runs.get(run_id)
        try:
            p = r.pipeline if r else load_pipeline(Path(row.project_path) / row.pipeline_file)
        except Exception:
            p = None
        f = self.fold(run_id)
        status, start, end, cost = f.status, f.start, f.end, f.cost
        steps = []
        if p:
            nos = station_numbers(p)
            now = time.time()
            for gi, item in enumerate(p.steps):
                par = isinstance(item, Parallel)
                for s in item.parallel if par else [item]:
                    steps.append({
                        "id": s.id, "no": nos[s.id], "name": s.name, "type": s.type,
                        "agent": (s.agent or p.agent) if s.type in ("agent", "action") else None,
                        "model": s.model, "effort": s.effort, "session": s.session, "machine": s.machine,
                        "context": (s.context or p.context) if s.type in ("agent", "action") else None,
                        "status": status.get(s.id, "wait"),
                        "secs": round(end.get(s.id, now) - start[s.id]) if s.id in start else 0,
                        "cost": round(cost[s.id], 4), "context_report": f.context.get(s.id),
                        "parallel_group": gi if par else None, "on_send_back": s.on_send_back, "on_fail": s.on_fail,
                        "stage": s.stage, "prompt": s.prompt or s.run,  # the step panel's Instructions (a check's command)
                        "carried_from": f.carried.get(s.id), "assign": s.assign, "shared": f.shared.get(s.id),
                    })
        return {"run": asdict(row), "steps": steps, "pending": self.asks.pending(run_id),
                "queue_position": self.locks.position(run_id), "earlier": self._earlier(row)}

    def _earlier(self, row) -> dict | None:
        """What the runs this one was re-run or iterated from spent, all the way back: each counts only its own steps."""
        out, seen, src = {"runs": 0, "usd": 0.0, "tokens": 0}, {row.id}, row.from_run
        while src and src not in seen:
            seen.add(src)
            try:
                r = self.store.get_run(src)
            except KeyError:  # deleted
                break
            out["runs"] += 1
            out["usd"] += r.cost_usd
            out["tokens"] += r.tokens
            src = r.from_run
        return out if out["runs"] else None

    def summary(self, run_id: int) -> dict:
        snap = self.snapshot(run_id)
        run, steps = snap["run"], snap["steps"]
        ended = run["status"] in _ENDED
        mini = "".join("w" if ended and s["status"] in ("run", "ask") else
                       {"done": "d", "run": "r", "ask": "a", "failed": "f"}.get(s["status"], "w") for s in steps)
        by_id = {s["id"]: s for s in steps}
        a = snap["pending"][0] if snap["pending"] else None  # the oldest: asks keep their opening order
        ask = None
        if a:
            s = by_id.get(a["step_id"]) or {}
            ask = {"ask_id": a["ask_id"], "kind": a["kind"], "step_id": a["step_id"], "no": s.get("no"),
                   "name": s.get("name"), "tool": a["payload"].get("tool"),
                   "write": a["payload"].get("write")}
        keys = ("id", "title", "pipeline_file", "branch", "status", "started_at", "ended_at", "cost_usd")
        return {**{k: run[k] for k in keys}, "mini": mini, "ask": ask,
                "running": [{"no": s["no"], "name": s["name"]} for s in steps if s["status"] == "run"],
                "resume_from": self.resume_station(run_id)}

    async def close(self) -> None:
        """Stop driving (statuses stay as they are, for recover()) and close the checkpoint DB."""
        await asyncio.gather(*list(self._tasks), return_exceptions=True)  # launches still opening their run
        for r in self._runs.values():
            r.ended = True  # no status changes on the way down (e.g. a cancelled permission ask expiring)
        tasks = [r.task for r in self._runs.values() if r.task]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for rid in self._runs:
            self.asks.drop(rid)
        self._runs.clear()
        if self._conn:
            await self._conn.close()
            self._conn = self._saver = None

    # ---- driving ----

    async def _open(self, run_id: int) -> _Run:
        row = self.store.get_run(run_id)
        project = Path(row.project_path)
        pipeline = load_pipeline(project / row.pipeline_file)
        slot = plan_slot(project, row.branch)
        await asyncio.to_thread(ensure_slot, slot, project)
        if self._saver is None:
            self._conn = await aiosqlite.connect(self.checkpoint_path)
            self._saver = AsyncSqliteSaver(self._conn)
            await self._sweep_checkpoints()
        away = await asyncio.to_thread(self.shared.away, project, pipeline) if self.shared else []
        graph = compile_pipeline(pipeline, self._steps, self._saver, row.from_step, row.to_step, away)
        r = _Run(run_id, project, pipeline, slot.cwd, row.slot_key, graph)
        r.may_run.set()
        for e in self.store.events(run_id):
            if e.kind == "step_status":
                r.status[e.step_id] = e.data["status"]
            elif e.kind == "session":
                r.sessions[e.step_id] = e.data["session_id"]
            elif e.kind == "output":
                r.outputs[e.step_id] = e.data["text"]
            elif e.kind == "input":
                r.values.update(e.data["values"])
            elif e.kind in ("iterate", "pickup"):
                r.note = e.data["note"]
            elif e.kind == "handed":
                r.note, r.handed = e.data["note"], e.data["request_id"]
        self._runs[run_id] = r
        return r

    async def _launch(self, run_id: int) -> None:
        try:
            r = await self._open(run_id)
        except Exception as e:
            self._fail_launch(run_id, self.store.get_run(run_id).slot_key, e)
            return
        row = self.store.get_run(run_id)
        self._emit(run_id, "run_started", None, {"pipeline_file": row.pipeline_file, "title": row.title})
        self._run_status(run_id, "running")
        r.task = asyncio.create_task(self._drive(r, self._first_state(r)))

    @staticmethod
    def _first_state(r: _Run) -> dict:
        """A re-run starts with its carried steps done, their sessions and input values; for others these are empty."""
        return {**initial_state(r.id), "status": {s: st for s, st in r.status.items() if st in ("done", "skipped")},
                "sessions": dict(r.sessions), "values": dict(r.values), "note": r.note}

    async def _recover(self, row) -> None:
        r = await self._open(row.id)
        if row.status == "paused":
            r.may_run.clear()
        cfg = config_for(row.id)
        state = await r.graph.aget_state(cfg)
        unanswered = self._unanswered(row.id)
        reopened = set()
        for it in state.interrupts:
            kind, step = it.value["kind"], it.value["step"]
            old = next((a for a in reversed(unanswered) if (a["kind"], a["step_id"]) == (kind, step)), None)
            if old:  # same ask_id, no new ask event
                self.asks.open(row.id, kind, step, old["payload"], ask_id=old["ask_id"])
                reopened.add(old["ask_id"])
        for a in unanswered:
            # a permission ask cannot survive a restart: the SDK call behind it is gone
            if a["ask_id"] not in reopened:
                self._emit(row.id, "answer", a["step_id"], {"ask_id": a["ask_id"], "decision": "expired", "note": None})
        # ponytail: a step reset by send-back that crashed before its new session event resumes the old session
        asking = {it.value["step"] for it in state.interrupts}
        r.resume = {s: r.sessions[s] for s, st in r.status.items()
                    if st in ("run", "ask") and s in r.sessions and s not in asking}
        if not state.values:  # crashed before the first checkpoint
            r.task = asyncio.create_task(self._drive(r, self._first_state(r)))
        elif state.interrupts:
            r.task = asyncio.create_task(self._drive(r, None, state.interrupts))
        elif state.next:
            self._refresh(r)
            r.task = asyncio.create_task(self._drive(r, None))
        else:
            await self._finish(r, self._final(r))

    async def _drive(self, r: _Run, inp: Any, interrupts=None) -> None:
        cfg = config_for(r.id)
        try:
            while True:
                if interrupts is None:
                    # never traced: LANGSMITH_TRACING in the shell would upload run state, input values included
                    with tracing_context(enabled=False):
                        out = await r.graph.ainvoke(inp, cfg, durability="sync")
                    interrupts = out.get("__interrupt__") or []
                    self._reconcile(r, out.get("status", {}), {i.value["step"] for i in interrupts})
                    live = {(i.value["kind"], i.value["step"]) for i in interrupts}
                    for a in self.asks.pending(r.id):  # permission asks are not interrupts
                        if a["kind"] not in LIVE_KINDS and (a["kind"], a["step_id"]) not in live:
                            self._expire(r, a["ask_id"])
                    if not interrupts:
                        break
                inp = await self._await_answer(r, interrupts)
                interrupts = None
                if inp is None:
                    return await self._finish(r, "stopped")
                if inp is _FAILED:
                    return await self._finish(r, "failed")
            final = self._final(r)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self._emit(r.id, "error", None, {"message": str(e)})
            final = "failed"
        await self._finish(r, final)

    async def _await_answer(self, r: _Run, interrupts) -> Command | object | None:
        waits = {}
        for it in interrupts:
            kind, step = it.value["kind"], it.value["step"]
            found = self.asks.find(r.id, kind, step)
            if found is None:
                row = self.store.get_run(r.id)
                payload = {}
                if kind == "budget":
                    payload = {"spent_usd": row.cost_usd, "budget_usd": row.budget_usd}
                elif kind == "input":
                    s = next(x for x in flat_steps(r.pipeline) if x.id == step)
                    payload = {"fields": [field_json(f) for f in s.fields], "values": it.value.get("values", {})}
                found = self._open_ask(r, kind, step, payload)
            if kind != "check_failed":  # a failed check keeps showing failed
                self._step(r, step, "ask")
            if kind == "gate" and self.shared:  # a gate assigned to a teammate: ask them too
                s = next(x for x in flat_steps(r.pipeline) if x.id == step)
                if s.assign and await asyncio.to_thread(self.shared.is_review, r.project, r.pipeline, s):
                    self.shared.watch_review(r, s, found[0])
            waits[found[1]] = (it.id, kind)
        self._refresh(r)
        done, _ = await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        fut = done.pop()
        iid, kind = waits[fut]
        decision, extra = fut.result()
        if kind == "budget" and decision == "stop":
            return None
        if kind == "check_failed" and decision == "stop":
            return _FAILED
        # the others re-interrupt on resume and find their open ask again
        value = ({"decision": decision, "note": extra} if kind == "gate" else
                 {"decision": decision, "values": extra} if kind == "input" else decision)
        return Command(resume={iid: value})

    async def _finish(self, r: _Run, status: RunStatus) -> None:
        if r.ended:
            return
        r.ended = True
        for ask_id in self.asks.drop(r.id):
            self._emit(r.id, "answer", None, {"ask_id": ask_id, "decision": status, "note": None})
        try:  # before the status change: no await may sit between "ended" and the slot release
            await self._clean_checkpoints(r.id, status)
        except Exception:
            logging.getLogger(__name__).exception("checkpoint prune failed for run %s", r.id)
        if r.handed and self.shared:  # a teammate waits for this: push the work and tell them
            await self.shared.finished(r, status)
        self._run_status(r.id, status)
        await self._next_in(r.slot_key)

    async def _clean_checkpoints(self, run_id: int, status: RunStatus) -> None:
        """Cleanup policy for an ended run. A failed run keeps its latest checkpoint: Resume needs it.
        A done or stopped run can never resume, so it keeps none. Active runs are never cleaned."""
        if self._conn is None or status not in _ENDED:
            return
        tid = str(run_id)
        keep = " AND checkpoint_id <> (SELECT MAX(checkpoint_id) FROM checkpoints WHERE thread_id=?)"
        args = (tid, tid) if status == "failed" else (tid,)
        await self._saver.setup()  # takes the lock itself
        async with self._saver.lock:  # the saver's writers share this connection
            for table in ("checkpoints", "writes"):
                await self._conn.execute(
                    f"DELETE FROM {table} WHERE thread_id=?" + (keep if status == "failed" else ""), args)
            await self._conn.commit()

    async def _sweep_checkpoints(self) -> None:
        """Apply the policy to runs that ended before it existed (or before a crash)."""
        await self._saver.setup()
        async with self._conn.execute("SELECT DISTINCT thread_id FROM checkpoints") as cur:
            tids = [t for (t,) in await cur.fetchall()]
        for tid in tids:
            try:
                st = self.store.get_run(int(tid)).status
            except (KeyError, ValueError):
                continue  # not ours to judge: leave it
            if st in _ENDED and int(tid) not in self._runs:
                await self._clean_checkpoints(int(tid), st)

    def _expire(self, r: _Run, ask_id: str, value: Any = None) -> None:
        """Close an ask nobody can answer any more; `value` is handed to whoever still waits on it."""
        self._emit(r.id, "answer", self.asks.get(ask_id)["step_id"], {"ask_id": ask_id, "decision": "expired", "note": None})
        if value is not None:
            self.asks.resolve(ask_id, value)
        else:
            self.asks.discard(ask_id)
        self._refresh(r)

    def _fail_launch(self, run_id: int, slot_key: str, e: Exception) -> None:
        self._emit(run_id, "error", None, {"message": str(e)})
        self._run_status(run_id, "failed")
        nxt = self.locks.release(slot_key)
        if nxt is not None:
            self._spawn(self._launch(nxt))

    async def _next_in(self, slot_key: str) -> None:
        nxt = self.locks.release(slot_key)
        if nxt is not None:
            await self._launch(nxt)

    # ---- helpers used by Steps ----

    def _emit(self, run_id: int, kind: str, step_id: str | None, data: dict, actor: Actor = "workbench") -> Event:
        e = self.store.append_event(run_id, actor, kind, step_id, data)
        self.bus.publish(e)
        return e

    def _run_status(self, run_id: int, status: RunStatus) -> None:
        if self.store.get_run(run_id).status != status:
            self.store.set_status(run_id, status)
            self._emit(run_id, "run_status", None, {"status": status})

    def _refresh(self, r: _Run) -> None:
        if r.ended:
            return
        if not r.may_run.is_set():
            self._run_status(r.id, "paused")
        else:
            self._run_status(r.id, "waiting" if self.asks.pending(r.id) else "running")

    def _step(self, r: _Run, step_id: str, status: str) -> None:
        if r.status.get(step_id, "wait") != status:
            r.status[step_id] = status
            self._emit(r.id, "step_status", step_id, {"status": status})

    def _reconcile(self, r: _Run, graph_status: dict, asking: set[str]) -> None:
        # picks up what only the graph knows, e.g. steps a send-back reset to wait
        for s in flat_steps(r.pipeline):
            if s.id not in asking:
                self._step(r, s.id, graph_status.get(s.id, "wait"))

    def _final(self, r: _Run) -> RunStatus:
        return "failed" if "failed" in r.status.values() else "done"

    def _open_ask(self, r: _Run, kind, step_id: str, payload: dict):
        ask_id, fut = self.asks.open(r.id, kind, step_id, payload)
        self._emit(r.id, "ask", step_id, {"ask_id": ask_id, "kind": kind, "payload": payload})
        return ask_id, fut

    def _unanswered(self, run_id: int) -> list[dict]:
        open_: dict[str, dict] = {}
        for e in self.store.events(run_id):
            if e.kind == "ask":
                open_[e.data["ask_id"]] = {"ask_id": e.data["ask_id"], "kind": e.data["kind"], "step_id": e.step_id,
                                           "payload": e.data["payload"]}
            elif e.kind == "answer":
                open_.pop(e.data["ask_id"], None)
        return list(open_.values())

    def _usage(self, r: _Run, step_id: str, res: StepResult) -> None:
        usd, tokens, extra = res.cost_usd, res.tokens, {"models": res.usage} if res.usage else {}
        if res.cumulative:  # the agent reported its session so far: count only what this call added
            before, rid = [], r.id
            while rid and not before:  # a session carried into a re-run or iteration was last reported in an earlier run
                before = next((e.data["totals"] for e in reversed(self.store.events(rid))
                               if e.kind == "usage" and e.data.get("session") == res.session_id and "totals" in e.data), [])
                rid = self.store.get_run(rid).from_run
            rows = usage.subtract(res.usage, before)
            usd, tokens = usage.totals(rows)
            extra = {"models": rows, "session": res.session_id, "totals": res.usage}
        if res.context:
            extra["context"] = res.context
        self.store.add_usage(r.id, usd, tokens)
        self._emit(r.id, "usage", step_id, {"usd": usd, "tokens": tokens, **extra})

    def _session(self, r: _Run, step_id: str, session_id: str) -> None:
        if r.sessions.get(step_id) != session_id:
            r.sessions[step_id] = session_id
            self._emit(r.id, "session", step_id, {"session_id": session_id})

    def _mirror(self, r: _Run, step_id: str):
        async def on_event(ev: AgentEvent) -> None:
            if ev.kind == "session":
                return self._session(r, step_id, ev.data["session_id"])
            if ev.kind == "live":  # a running estimate: the step's usage event replaces it
                return self._emit(r.id, "live", step_id, ev.data)
            self.store.append_transcript(r.id, step_id, {"ts": time.time(), "kind": ev.kind, **ev.data})
            # results, and what a subagent says or thinks, live in the transcript only
            if ev.kind != "tool_result" and not (ev.data.get("agent") and ev.kind in ("text", "thinking")):
                self._emit(r.id, ev.kind, step_id, ev.data, "agent")
            if r.held.get(step_id) and not self._asking(r, step_id):
                self._release_held(r, step_id)
        return on_event

    def _provider(self, r: _Run, step_id: str) -> Provider:
        step = next(s for s in flat_steps(r.pipeline) if s.id == step_id)
        return self.providers[step.agent or r.pipeline.agent]

    def _live(self, run_id: int) -> _Run:
        r = self._runs.get(run_id)
        if r is None or r.ended or r.task is None:
            raise ValueError("run is not active")
        return r
