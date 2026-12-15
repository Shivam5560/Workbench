"""Reviews and hand-offs between teammates (shared.py holds the database and git parts).

A step with `assign: <email>` belongs to that person. On anyone else's computer:
- a gate (or a row of gates) assigned to them is a review: the run asks them, and their answer resolves the gate;
- other steps are handed off: consecutive steps with the same `assign` go together. The work is pushed, the
  teammate's Workbench runs just those steps on the same branch, starting from the outputs so far, then pushes back
  and the run here pulls and carries on.
Without a shared database, assigned steps run here as usual."""
from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING

from workbench import report, shared
from workbench.pipeline import Pipeline, Step, flat_steps
from workbench.shared import FINAL, POLL_S, SharedError, same

if TYPE_CHECKING:
    from workbench.engine.runner import Runner, _Run

log = logging.getLogger(__name__)
HANDED_NOTE = ("{name} handed you this work from run {run} on their computer. The steps before yours are done and "
               "their work is on this branch; their outputs are above.{note} Do your steps and leave the rest.")


def blocks(p: Pipeline) -> list[list[Step]]:
    """Runs of consecutive steps with the same `assign`."""
    out: list[list[Step]] = []
    prev: Step | None = None
    for s in flat_steps(p):
        if s.assign and prev is not None and same(prev.assign, s.assign):
            out[-1].append(s)
        elif s.assign:
            out.append([s])
        prev = s
    return out


def handed_steps(p: Pipeline, email: str | None) -> list[list[Step]]:
    """The blocks someone else does, without the ones made only of gates (those are reviews)."""
    return [b for b in blocks(p) if not same(b[0].assign, email) and any(s.type != "gate" for s in b)]


def review_gate(p: Pipeline, step: Step, email: str | None) -> bool:
    return step.type == "gate" and bool(step.assign) and not same(step.assign, email) and not any(
        step in b for b in handed_steps(p, email))


class Hub:
    def __init__(self, runner: Runner):
        self.runner, self.store = runner, runner.store
        self._watching: set[str] = set()
        self._progress: dict[str, tuple] = {}

    # ---- setup ----

    def ctx(self, project: Path) -> tuple[shared.DB, str, tuple[str, str]]:
        url = shared.url_of(self.store, project)
        if not url:
            raise SharedError("Shared isn't set up for this project. Add a database in Project settings.")
        who = shared.me(project)
        return shared.db_for(url), shared.repo_id(project), who

    def email(self, project: Path) -> str | None:
        """Mine when Shared is set up; None means everything runs here."""
        if not shared.url_of(self.store, project):
            return None
        try:
            return shared.me(project)[0]
        except SharedError:
            return None

    def away(self, project: Path, p: Pipeline) -> list[list[Step]]:
        email = self.email(project)
        return handed_steps(p, email) if email else []

    def is_review(self, project: Path, p: Pipeline, step: Step) -> bool:
        email = self.email(project)
        return bool(email) and review_gate(p, step, email)

    def _name(self, db: shared.DB, repo: str, email: str) -> str:
        return next((m["name"] for m in shared.members(db, repo) if same(m["email"], email)), None) or email

    def _request_of(self, run_id: int, kind: str, step_id: str | None = None, ask_id: str | None = None) -> str | None:
        """An open request this run made earlier (e.g. before a restart)."""
        rid = None
        for e in self.store.events(run_id):
            if e.kind == kind and (step_id is None or e.step_id == step_id) and (
                    ask_id is None or e.data.get("ask_id") == ask_id):
                rid = e.data["request_id"]
            elif e.kind == "returned" and rid and e.data.get("request_id") == rid:
                rid = None
        return rid

    async def _report(self, run_id: int) -> str:
        try:  # the snapshot on the loop (runner state), the git work off it
            return (await asyncio.to_thread(report.render, self.store, self.runner.snapshot(run_id)))[0]
        except Exception:
            log.exception("report for run %s", run_id)
            return ""

    # ---- the run that hands work on ----

    async def handoff(self, run: _Run, block: list[Step], state: dict) -> dict:
        from workbench.engine.steps import StepFailed
        R, first, ids = self.runner, block[0], [s.id for s in block]
        try:
            db, repo, who = await asyncio.to_thread(self.ctx, run.project)
        except SharedError as e:
            R._step(run, first.id, "failed")
            raise StepFailed(f"{first.name}: {e}") from e
        to_name = await asyncio.to_thread(self._name, db, repo, first.assign)
        rid = self._request_of(run.id, "handoff", first.id)
        if rid is None:
            row = self.store.get_run(run.id)
            try:
                branch = await asyncio.to_thread(shared.push_work, run.cwd,
                                                 f"Workbench: hand {first.name} of run {run.id} to {to_name}")
            except (SharedError, RuntimeError) as e:
                R._step(run, first.id, "failed")
                raise StepFailed(f"Couldn't hand {first.name} to {to_name}: {e}") from e
            order = flat_steps(run.pipeline)
            files = {f.id for f in run.pipeline.inputs if f.kind == "files"}
            payload = {"run": run.id, "pipeline_file": row.pipeline_file, "branch": branch, "steps": ids,
                       "step_names": [s.name for s in block], "carried": [s.id for s in order[:order.index(first)]],
                       "outputs": dict(run.outputs), "values": dict(state.get("values") or {}),
                       "inputs": {k: v for k, v in row.inputs.items() if k not in files},
                       "report": await self._report(run.id), "note": state.get("note")}
            rid = await asyncio.to_thread(shared.create, db, repo, "handoff", who, first.assign, row.title, first.id, payload)
            R._emit(run.id, "handoff", first.id, {"request_id": rid, "to": first.assign, "to_name": to_name,
                                                   "from_name": who[1], "steps": ids, "branch": branch})
        for sid in ids:
            R._step(run, sid, "run")
        last, r = None, None
        try:
            while True:
                try:
                    r = await asyncio.to_thread(shared.get, db, rid)
                except SharedError as e:  # the database is away for a moment: keep waiting
                    log.warning("hand-off %s: %s", rid, e)
                    await asyncio.sleep(POLL_S)
                    continue
                if r is None:
                    raise StepFailed(f"The hand-off of {first.name} is gone from the shared database.")
                now = (r["status"], (r["reply"].get("progress") or {}).get("done"))
                if now != last:
                    last = now
                    R._emit(run.id, "handoff_progress", first.id, {"request_id": rid, "status": r["status"],
                                                                    "progress": r["reply"].get("progress"),
                                                                    "to_name": to_name})
                if r["status"] in FINAL:
                    break
                await asyncio.sleep(POLL_S)
        except asyncio.CancelledError:  # Stop: the teammate's request goes away
            try:
                await asyncio.to_thread(shared.update, db, rid, "withdrawn", None, ("open", "accepted"))
            except SharedError:
                pass
            raise
        reply = r["reply"]
        to_name = reply.get("by") or to_name
        if r["status"] == "done":
            try:
                await asyncio.to_thread(shared.pull_work, run.cwd, r["payload"]["branch"])
            except RuntimeError as e:
                R._step(run, first.id, "failed")
                raise StepFailed(f"{to_name} finished {first.name}, but pulling their work failed: {e}") from e
            for sid, text in (reply.get("outputs") or {}).items():
                if sid in ids:
                    R._steps._output(run, sid, text)
            R._emit(run.id, "returned", first.id, {"request_id": rid, "to": first.assign, "to_name": to_name,
                                                    "words": "finished their steps", "status": "done"})
            for sid in ids:
                R._step(run, sid, "done")
            return {"status": {sid: "done" for sid in ids}, "values": reply.get("values") or {}}
        words = {"declined": "declined", "failed": "couldn't finish", "withdrawn": "withdrew"}.get(r["status"], r["status"])
        why = reply.get("note") or reply.get("error") or ""
        R._emit(run.id, "returned", first.id, {"request_id": rid, "to": first.assign, "to_name": to_name,
                                                "words": f"{words} {first.name}", "status": r["status"], "note": why})
        R._step(run, first.id, "failed")
        raise StepFailed(f"{to_name} {words} {first.name}" + (f": {why}" if why else "."))

    def watch_review(self, run: _Run, step: Step, ask_id: str) -> None:
        if ask_id not in self._watching:
            self._watching.add(ask_id)
            self.runner._spawn(self._review(run, step, ask_id))

    async def _review(self, run: _Run, step: Step, ask_id: str) -> None:
        R = self.runner
        try:
            db, repo, who = await asyncio.to_thread(self.ctx, run.project)
            to_name = await asyncio.to_thread(self._name, db, repo, step.assign)
            rid = self._request_of(run.id, "review", ask_id=ask_id)
            if rid is None:
                row = self.store.get_run(run.id)
                branch = await asyncio.to_thread(shared.push_work, run.cwd,
                                                 f"Workbench: {step.name} of run {run.id}, for {to_name} to review")
                payload = {"run": run.id, "pipeline_file": row.pipeline_file, "branch": branch,
                           "step_names": [step.name], "report": await self._report(run.id),
                           "can_send_back": bool(step.on_send_back)}
                rid = await asyncio.to_thread(shared.create, db, repo, "review", who, step.assign, row.title, step.id, payload)
                R._emit(run.id, "review", step.id, {"request_id": rid, "ask_id": ask_id, "to": step.assign,
                                                     "to_name": to_name, "from_name": who[1], "branch": branch})
            while R.asks.is_open(ask_id):
                try:
                    r = await asyncio.to_thread(shared.get, db, rid)
                except SharedError as e:
                    log.warning("review %s: %s", rid, e)
                    r = {"status": shared.OPEN, "reply": {}}
                if r is None or r["status"] in ("withdrawn", "done", "failed", "declined"):
                    return
                if r["status"] in ("approved", "sent_back"):
                    decision = "approve" if r["status"] == "approved" else "send_back"
                    try:
                        await R.answer(run.id, ask_id, decision, r["reply"].get("note"), by=r["reply"].get("by") or to_name)
                    except (KeyError, ValueError) as e:
                        R._emit(run.id, "text", step.id, {"text": f"{to_name}'s answer couldn't be used: {e}"})
                    return
                await asyncio.sleep(POLL_S)
            await asyncio.to_thread(shared.update, db, rid, "withdrawn", None, (shared.OPEN,))
        except (SharedError, RuntimeError) as e:
            R._emit(run.id, "text", step.id, {"text": f"Couldn't ask {step.assign} to review: {e} Answer it yourself."})
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("review of run %s", run.id)
        finally:
            self._watching.discard(ask_id)

    # ---- the teammate's side ----

    def inbox(self) -> list[dict]:
        out, done = [], set()
        for p in self.store.projects():
            url = shared.url_of(self.store, p["path"])
            if not url:
                continue
            try:
                db, repo, who = self.ctx(Path(p["path"]))
            except SharedError:
                continue
            if (url, repo) in done:  # two clones of one repo: list once
                continue
            done.add((url, repo))
            out += [{**shared.public(r), "project": p["key"], "project_name": Path(p["path"]).name}
                    for r in shared.inbox(db, repo, who[0])]
        return sorted(out, key=lambda x: x["created_at"])

    def _mine(self, project: Path, rid: str, kind: str) -> tuple[shared.DB, dict, tuple[str, str]]:
        db, repo, who = self.ctx(project)
        r = shared.get(db, rid)
        if r is None or r["repo"] != repo or not same(r["to_email"], who[0]) or r["kind"] != kind:
            raise KeyError(rid)
        return db, r, who

    def decide(self, project: Path, rid: str, decision: str, note: str | None) -> None:
        if decision not in ("approve", "send_back"):
            raise ValueError("decision must be approve or send_back")
        db, r, who = self._mine(project, rid, "review")
        if decision == "send_back" and not r["payload"].get("can_send_back"):
            raise ValueError("This review can only approve.")
        status = "approved" if decision == "approve" else "sent_back"
        if not shared.update(db, rid, status, {"note": (note or "").strip() or None, "by": who[1]}, (shared.OPEN,)):
            raise ValueError("This review was already answered or withdrawn.")

    def decline(self, project: Path, rid: str, note: str | None) -> None:
        db, r, who = self._mine(project, rid, "handoff")
        if not shared.update(db, rid, "declined", {"note": (note or "").strip() or None, "by": who[1]}, (shared.OPEN,)):
            raise ValueError("This hand-off was already taken or withdrawn.")

    async def accept(self, project: Path, rid: str, budget_usd: float) -> int:
        db, r, who = await asyncio.to_thread(self._mine, project, rid, "handoff")
        if r["status"] != shared.OPEN:
            raise ValueError("This hand-off was already taken or withdrawn.")
        p = r["payload"]
        if not (project / p["pipeline_file"]).is_file():  # runs read the pipeline from the project folder
            raise ValueError(f"{p['pipeline_file']} isn't in your copy of the project. Pull the latest changes, then accept.")
        await asyncio.to_thread(shared.fetch_branch, project, p["branch"])
        handed = {"request_id": rid, "steps": p["steps"], "carried": p["carried"], "outputs": p["outputs"],
                  "values": p["values"], "from_name": r["from_name"], "from_run": p["run"], "note": p.get("note")}
        run_id = await self.runner.start(project, p["pipeline_file"], r["title"], p["branch"], budget_usd,
                                         p.get("inputs") or {}, handed=handed)
        if not await asyncio.to_thread(shared.update, db, rid, "accepted", {"run": run_id}, (shared.OPEN,)):
            await self.runner.stop(run_id)
            raise ValueError("This hand-off was withdrawn just now.")
        return run_id

    async def finished(self, run: _Run, status: str) -> None:
        """A handed run ended here: push the work and answer the hand-off."""
        rid = run.handed
        try:
            db, _, who = await asyncio.to_thread(self.ctx, run.project)
            row = self.store.get_run(run.id)
            ids = self._block_ids(run)
            if status == "done":
                try:
                    await asyncio.to_thread(shared.push_work, run.cwd, f"Workbench: {row.title}, steps done by a teammate")
                except (SharedError, RuntimeError) as e:
                    await asyncio.to_thread(shared.update, db, rid, "failed", {"error": f"pushing the work failed: {e}"},
                                            ("accepted", "open"))
                    return
                outputs = {s: run.outputs[s] for s in ids if s in run.outputs}
                await asyncio.to_thread(shared.update, db, rid, "done", {
                    "outputs": outputs, "values": run.values, "progress": {"done": len(ids), "total": len(ids)},
                    "by": who[1]},
                    ("accepted", "open"))
            else:
                why = next((e.data["message"] for e in reversed(self.store.events(run.id)) if e.kind == "error"), status)
                await asyncio.to_thread(shared.update, db, rid, "failed", {"error": why, "by": who[1]}, ("accepted", "open"))
        except Exception:
            log.exception("answering hand-off %s", rid)

    def _block_ids(self, run: _Run) -> list[str]:
        row = self.store.get_run(run.id)
        order = [s.id for s in flat_steps(run.pipeline)]
        a, b = order.index(row.from_step), order.index(row.to_step)
        return order[a:b + 1]

    # ---- every few seconds ----

    async def loop(self) -> None:
        while True:
            try:
                await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("shared tick failed")
            await asyncio.sleep(POLL_S)

    async def _tick(self) -> None:
        for p in self.store.projects():
            if shared.url_of(self.store, p["path"]):
                try:
                    db, repo, who = await asyncio.to_thread(self.ctx, Path(p["path"]))
                    await asyncio.to_thread(shared.seen, db, repo, *who)
                except SharedError:
                    pass
        for run in list(self.runner._runs.values()):
            if not run.handed or run.ended:
                continue
            ids = self._block_ids(run)
            done = sum(run.status.get(s) in ("done", "skipped") for s in ids)
            mark = (done, len(ids))
            if self._progress.get(run.handed) != mark:
                try:
                    db, _, _ = await asyncio.to_thread(self.ctx, run.project)
                    await asyncio.to_thread(shared.update, db, run.handed,
                                            None, {"progress": {"done": done, "total": len(ids), "at": time.time()}})
                    self._progress[run.handed] = mark
                except SharedError:
                    pass

