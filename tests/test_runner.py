import sys
import asyncio
import json
import sqlite3
from pathlib import Path

import pytest
import yaml

from workbench import usage
from workbench.bus import EventBus
from workbench.engine.runner import Runner
from workbench.linked import LinkedFolder, linked_folders, set_access
from workbench.providers.base import FolderAsk, QuestionAsk
from workbench.providers.base import AgentEvent, PermissionAsk, StepResult
from workbench.providers.fake import FakeProvider
from workbench.slots import SlotLocks
from workbench.store import Store

PIPE = ".claude/pipelines/p.yaml"
MVN = PermissionAsk("a", "Bash", {"command": "mvn -q test"}, "Bash(mvn *)")


def agent(i, **kw):
    return {"id": i, "name": i.upper(), "type": "agent", "prompt": f"do {i}", **kw}


GATE = {"id": "g", "name": "G", "type": "gate", "on_send_back": "a"}
CHECK = {"id": "c", "name": "C", "type": "check", "run": "exit 0"}
ACTION = {"id": "m", "name": "M", "type": "action", "prompt": "open mr"}


def write_pipeline(project, *steps, file=PIPE, **top):
    f = project / file
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(yaml.safe_dump({"name": "T", **top, "steps": list(steps)}), encoding="utf-8")


@pytest.fixture
def tmp_home(tmp_path, monkeypatch):
    h = (tmp_path / "wb home").resolve()
    monkeypatch.setenv("WORKBENCH_HOME", str(h))
    return h


@pytest.fixture
def project(tmp_path):
    p = (tmp_path / "my project").resolve()
    p.mkdir()
    write_pipeline(p, agent("a"), GATE, CHECK, ACTION)
    return p


@pytest.fixture
def fake():
    return FakeProvider({})


def make_runner(home, fake):
    store = Store(home)
    return Runner(store, {"claude-code": fake, "codex": fake}, SlotLocks(), EventBus(), home / "checkpoints.sqlite")


@pytest.fixture
async def runner(tmp_home, fake):
    r = make_runner(tmp_home, fake)
    yield r
    await r.close()


async def until(cond, timeout=10.0):
    for _ in range(int(timeout / 0.01)):
        v = cond()
        if v:
            return v
        await asyncio.sleep(0.01)
    raise AssertionError("condition not met in time")


def ask_of(runner, rid, kind):
    return next((a for a in runner.snapshot(rid)["pending"] if a["kind"] == kind), None)


def status(runner, rid):
    return runner.store.get_run(rid).status


def kinds(runner, rid):
    return [e.kind for e in runner.store.events(rid)]


async def test_happy_path_events_and_status(runner, project, fake):
    fake.script = {"a": [AgentEvent("tool", {"verb": "Read", "target": "a.py", "meta": None, "diff": None}), MVN,
                         StepResult(True, "s-a", 0.02, 50, "read it")]}
    rid = await runner.start(project, PIPE, "t", None)
    seen = []

    async def listen():
        async for e in runner.bus.subscribe(rid):
            seen.append(e)
            if e.kind == "run_status" and e.data["status"] == "done":
                return

    listener = asyncio.create_task(listen())
    perm = await until(lambda: ask_of(runner, rid, "permission"))
    assert perm["step_id"] == "a" and perm["payload"]["rule"] == "Bash(mvn *)"
    assert status(runner, rid) == "waiting"
    await runner.answer(rid, perm["ask_id"], "allow_once")
    gate = await until(lambda: ask_of(runner, rid, "gate"))
    await runner.answer(rid, gate["ask_id"], "approve", "lgtm")
    await asyncio.wait_for(listener, 10)

    assert status(runner, rid) == "done"
    ks = kinds(runner, rid)
    assert {"run_started", "step_status", "tool", "ask", "answer", "usage", "run_status"} <= set(ks)
    snap = runner.snapshot(rid)
    assert [(s["id"], s["no"], s["status"]) for s in snap["steps"]] == [
        ("a", "01", "done"), ("g", "02", "done"), ("c", "03", "done"), ("m", "04", "done")]
    assert snap["steps"][0]["cost"] == pytest.approx(0.02) and snap["pending"] == []
    assert snap["run"]["cost_usd"] == pytest.approx(0.02) and snap["run"]["tokens"] == 50
    # store first, then publish: everything the bus delivered is already in the store, same seq
    stored = {e.seq: e for e in runner.store.events(rid)}
    assert seen and all(stored[e.seq] == e for e in seen)
    tr = runner.store.transcript(rid, "a")
    assert [e["kind"] for e in tr][:2] == ["prompt", "tool"] and tr[0]["text"].strip()
    assert [s.step_id for s in fake.requests] == ["a", "m"]


async def test_always_allow_writes_settings_local(runner, project, fake):
    fake.script = {"a": [MVN]}
    rid = await runner.start(project, PIPE, "t", None)
    perm = await until(lambda: ask_of(runner, rid, "permission"))
    await runner.answer(rid, perm["ask_id"], "always")
    await until(lambda: ask_of(runner, rid, "gate"))
    data = json.loads((project / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert data["permissions"]["allow"] == ["Bash(mvn *)"]


async def test_bad_decision_and_unknown_ask_rejected(runner, project, fake):
    fake.script = {"a": [MVN]}
    rid = await runner.start(project, PIPE, "t", None)
    perm = await until(lambda: ask_of(runner, rid, "permission"))
    with pytest.raises(ValueError):
        await runner.answer(rid, perm["ask_id"], "approve")
    with pytest.raises(KeyError):
        await runner.answer(rid, "nope", "allow_once")
    assert ask_of(runner, rid, "permission")["ask_id"] == perm["ask_id"]


async def test_message_steers_running_step(runner, project, fake):
    write_pipeline(project, agent("implement"))
    fake.delay = 0.05
    fake.script = {"implement": [AgentEvent("text", {"text": "working"})] * 6}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: runner.snapshot(rid)["steps"][0]["status"] == "run")
    await runner.message(rid, "implement", "also cover a zero fee")
    assert fake.steered == [("implement", "also cover a zero fee")]
    msg = [e for e in runner.store.events(rid) if e.kind == "message"]
    assert msg[0].step_id == "implement" and msg[0].actor == "you" and msg[0].data == {"text": "also cover a zero fee"}
    await until(lambda: status(runner, rid) == "done")


async def test_message_to_finished_step_rejected(runner, project, fake):
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: ask_of(runner, rid, "gate"))
    with pytest.raises(ValueError, match="step is not running"):
        await runner.message(rid, "a", "hello")
    with pytest.raises(ValueError, match="step is not running"):
        await runner.message(rid, "c", "hello")
    assert fake.steered == []


async def test_follow_up_on_finished_step_records_reply(runner, project, fake, monkeypatch):
    fake.script = {"a": [StepResult(True, "sess-a", 0.0, 0, "ok")]}
    calls = []
    orig = fake.follow_up

    async def spy(session_id, cwd, text, on_event, folders=(), **_):
        calls.append((session_id, cwd))
        return await orig(session_id, cwd, text, on_event)

    monkeypatch.setattr(fake, "follow_up", spy)
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: ask_of(runner, rid, "gate"))
    await runner.follow_up(rid, "a", "why that file?")
    assert calls == [("sess-a", project)]
    evs = [(e.kind, e.data) for e in runner.store.events(rid) if e.step_id == "a" and e.kind in ("message", "reply", "text")]
    assert evs == [("message", {"text": "why that file?"}), ("text", {"text": "fake follow-up: why that file?"}),
                   ("reply", {"text": "done"})]
    with pytest.raises(ValueError):
        await runner.follow_up(rid, "m", "not run yet")


async def test_a_cumulative_report_counts_only_what_each_call_added(runner, project, fake, monkeypatch):
    def so_far(n, usd):
        return StepResult(True, "sess-a", usd, n, "ok", usage=[usage.row("m", n, 0, 0, 0, usd)], cumulative=True)

    fake.script = {"a": [so_far(100, 0.10)]}
    seen = []

    async def follow_up(session_id, cwd, text, on_event, folders=(), **kw):
        seen.append(kw)
        return so_far(150, 0.17)

    monkeypatch.setattr(fake, "follow_up", follow_up)
    write_pipeline(project, agent("a", model="m-1", effort="high"), GATE)
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: ask_of(runner, rid, "gate"))
    await runner.follow_up(rid, "a", "why?")
    row = runner.store.get_run(rid)
    assert (round(row.cost_usd, 6), row.tokens) == (0.17, 150)
    assert [e.data["tokens"] for e in runner.store.events(rid) if e.kind == "usage"] == [100, 50]
    assert seen == [{"model": "m-1", "effort": "high", "context": "full"}]


async def test_a_session_resumed_in_a_later_run_counts_only_what_it_added(runner, project, fake):
    def so_far(n, usd):
        return StepResult(True, "sess-a", usd, n, "ok", usage=[usage.row("m", n, 0, 0, 0, usd)], cumulative=True)

    fake.script = {"a": [so_far(100, 0.10)]}
    write_pipeline(project, agent("a"))
    first = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, first) == "done")
    fake.script = {"a": [so_far(150, 0.17)]}
    second = await runner.rerun_from(first, "a", "again")
    await until(lambda: status(runner, second) == "done")
    fake.script = {"a": [so_far(180, 0.20)]}
    third = await runner.rerun_from(second, "a", "once more")  # two runs back, the session's totals are still found
    await until(lambda: status(runner, third) == "done")
    assert [runner.store.get_run(r).tokens for r in (first, second, third)] == [100, 50, 30]
    assert runner.store.get_run(third).cost_usd == pytest.approx(0.03)


async def test_budget_pause_before_agent_step(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b"))
    fake.script = {"a": [StepResult(True, "s-a", 0.12, 10, "ok")]}
    rid = await runner.start(project, PIPE, "t", None, budget_usd=0.10)
    ask = await until(lambda: ask_of(runner, rid, "budget"))
    assert ask["step_id"] == "b" and [r.step_id for r in fake.requests] == ["a"]
    assert status(runner, rid) == "waiting"
    with pytest.raises(ValueError):
        await runner.answer(rid, ask["ask_id"], "approve")
    await runner.answer(rid, ask["ask_id"], "raise")
    await until(lambda: status(runner, rid) == "done")
    assert runner.store.get_run(rid).budget_usd == pytest.approx(5.10)
    assert [r.step_id for r in fake.requests] == ["a", "b"]


async def test_budget_stop_ends_run(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b"))
    fake.script = {"a": [StepResult(True, "s-a", 0.12, 10, "ok")]}
    rid = await runner.start(project, PIPE, "t", None, budget_usd=0.10)
    ask = await until(lambda: ask_of(runner, rid, "budget"))
    await runner.answer(rid, ask["ask_id"], "stop")
    await until(lambda: status(runner, rid) == "stopped")
    assert [r.step_id for r in fake.requests] == ["a"] and runner.snapshot(rid)["pending"] == []


async def test_queued_run_starts_after_first_finishes(runner, project, fake):
    r1 = await runner.start(project, PIPE, "one", None)
    gate1 = await until(lambda: ask_of(runner, r1, "gate"))
    r2 = await runner.start(project, PIPE, "two", None)
    assert status(runner, r2) == "queued" and runner.snapshot(r2)["queue_position"] == 1
    await asyncio.sleep(0.1)
    assert [r.run_id for r in fake.requests] == [r1]
    await runner.answer(r1, gate1["ask_id"], "approve")
    await until(lambda: status(runner, r1) == "done")
    gate2 = await until(lambda: ask_of(runner, r2, "gate"))
    assert status(runner, r2) == "waiting" and runner.snapshot(r2)["queue_position"] == 0
    assert "run_started" in kinds(runner, r2)
    await runner.answer(r2, gate2["ask_id"], "approve")
    await until(lambda: status(runner, r2) == "done")


async def test_pause_holds_next_agent_step_until_resume(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b"))
    fake.script = {"a": [MVN]}
    rid = await runner.start(project, PIPE, "t", None)
    perm = await until(lambda: ask_of(runner, rid, "permission"))
    await runner.pause(rid)
    assert status(runner, rid) == "paused"
    await runner.answer(rid, perm["ask_id"], "allow_once")
    await until(lambda: runner.snapshot(rid)["steps"][0]["status"] == "done")
    await asyncio.sleep(0.1)
    assert [r.step_id for r in fake.requests] == ["a"] and status(runner, rid) == "paused"
    await runner.resume(rid)
    await until(lambda: status(runner, rid) == "done")
    assert [r.step_id for r in fake.requests] == ["a", "b"]


async def test_recover_republishes_pending_gate(tmp_home, project):
    fa = FakeProvider({})
    a = make_runner(tmp_home, fa)
    rid = await a.start(project, PIPE, "t", None)
    gate = await until(lambda: ask_of(a, rid, "gate"))
    await a.close()
    assert a.store.get_run(rid).status == "waiting"

    fb = FakeProvider({})
    b = make_runner(tmp_home, fb)
    try:
        await b.recover()
        assert b.snapshot(rid)["pending"] == [gate]
        await asyncio.sleep(0.1)
        assert fb.requests == []
        assert [s["status"] for s in b.snapshot(rid)["steps"]][:2] == ["done", "ask"]
        await b.answer(rid, gate["ask_id"], "approve")
        await until(lambda: b.store.get_run(rid).status == "done")
        assert [r.step_id for r in fb.requests] == ["m"]
        assert len([e for e in b.store.events(rid) if e.kind == "ask"]) == 1
    finally:
        await b.close()


async def test_restart_during_permission_reruns_step_with_resume(tmp_home, project):
    fa = FakeProvider({"a": [AgentEvent("session", {"session_id": "s1"}), MVN]})
    a = make_runner(tmp_home, fa)
    rid = await a.start(project, PIPE, "t", None)
    perm = await until(lambda: ask_of(a, rid, "permission"))
    await a.close()

    fb = FakeProvider({})
    b = make_runner(tmp_home, fb)
    try:
        await b.recover()
        gate = await until(lambda: ask_of(b, rid, "gate"))
        assert [(r.step_id, r.resume_session) for r in fb.requests] == [("a", "s1")]
        assert [p["kind"] for p in b.snapshot(rid)["pending"]] == ["gate"]
        expired = [e.data for e in b.store.events(rid) if e.kind == "answer"]
        assert expired == [{"ask_id": perm["ask_id"], "decision": "expired", "note": None}]
        await b.answer(rid, gate["ask_id"], "approve")
        await until(lambda: b.store.get_run(rid).status == "done")
        # only the interrupted step resumes its session; later steps start fresh
        assert [(r.step_id, r.resume_session) for r in fb.requests] == [("a", "s1"), ("m", None)]
    finally:
        await b.close()


async def test_stop_cancels_provider_and_releases_slot(runner, project, fake, monkeypatch):
    write_pipeline(project, agent("implement"))
    fake.script = {"implement": [PermissionAsk("implement", "Bash", {"command": "mvn test"}, "Bash(mvn *)")]}
    cancelled = []
    orig = fake.cancel

    async def spy(run_id, step_id):
        cancelled.append((run_id, step_id))
        await orig(run_id, step_id)

    monkeypatch.setattr(fake, "cancel", spy)
    rid = await runner.start(project, PIPE, "t", None)
    queued = await runner.start(project, PIPE, "queued", None)
    await until(lambda: ask_of(runner, rid, "permission"))
    await runner.stop(queued)
    assert status(runner, queued) == "stopped" and runner.snapshot(queued)["queue_position"] == 0
    await runner.stop(rid)
    assert cancelled == [(rid, "implement")]
    assert status(runner, rid) == "stopped" and runner.snapshot(rid)["pending"] == []
    assert runner.snapshot(rid)["steps"][0]["status"] != "failed"  # cut short by Stop, not a failure
    fake.script = {}
    nxt = await runner.start(project, PIPE, "next", None)
    assert runner.snapshot(nxt)["queue_position"] == 0
    await until(lambda: status(runner, nxt) == "done")
    assert [r.run_id for r in fake.requests] == [rid, nxt]


async def test_send_back_refused_when_gate_has_no_target(runner, project, fake):
    write_pipeline(project, agent("a"), {"id": "g", "name": "G", "type": "gate"}, ACTION)
    rid = await runner.start(project, PIPE, "t", None)
    gate = await until(lambda: ask_of(runner, rid, "gate"))
    with pytest.raises(ValueError, match="nowhere to send"):
        await runner.answer(rid, gate["ask_id"], "send_back", "redo")
    assert ask_of(runner, rid, "gate")["ask_id"] == gate["ask_id"] and status(runner, rid) == "waiting"
    assert "answer" not in kinds(runner, rid)
    await runner.answer(rid, gate["ask_id"], "approve")
    await until(lambda: status(runner, rid) == "done")


async def test_start_refuses_pipeline_with_unwired_agent(tmp_home, project):
    write_pipeline(project, agent("a"), agent("review", agent="codex"))
    r = Runner(Store(tmp_home), {"claude-code": FakeProvider({})}, SlotLocks(), EventBus(), tmp_home / "c.sqlite")
    try:
        with pytest.raises(ValueError, match="codex is not set up yet"):
            await r.start(project, PIPE, "t", None)
        assert r.store.runs(project) == []
    finally:
        await r.close()


async def test_send_back_resets_downstream_stations_at_once(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b"), GATE, ACTION)
    rid = await runner.start(project, PIPE, "t", None)
    gate = await until(lambda: ask_of(runner, rid, "gate"))
    await runner.answer(rid, gate["ask_id"], "send_back", "again")
    # no await between: the graph has not resumed yet, the stations already show the reset
    assert [(s["id"], s["status"]) for s in runner.snapshot(rid)["steps"]] == [
        ("a", "wait"), ("b", "wait"), ("g", "wait"), ("m", "wait")]
    gate2 = await until(lambda: ask_of(runner, rid, "gate"))
    await runner.answer(rid, gate2["ask_id"], "approve")
    await until(lambda: status(runner, rid) == "done")
    assert [r.step_id for r in fake.requests] == ["a", "b", "a", "b", "m"]


async def test_always_allow_in_worktree_writes_project_and_worktree(runner, git_repo, fake):
    write_pipeline(git_repo, agent("a"))
    fake.script = {"a": [MVN]}
    rid = await runner.start(git_repo, PIPE, "t", "feature/x")
    perm = await until(lambda: ask_of(runner, rid, "permission"))
    cwd = runner._runs[rid].cwd
    assert cwd != git_repo
    await runner.answer(rid, perm["ask_id"], "always")
    await until(lambda: status(runner, rid) == "done")
    for folder in (git_repo, cwd):
        data = json.loads((folder / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
        assert data["permissions"]["allow"] == ["Bash(mvn *)"], folder


async def test_stop_kills_the_check_process_tree(runner, project, fake, tmp_path):
    marker = tmp_path / "child ran"
    child = tmp_path / "child.py"
    child.write_text(f"import pathlib, time\ntime.sleep(1.5)\npathlib.Path({str(marker)!r}).write_text('x')\n")
    parent = tmp_path / "parent.py"
    parent.write_text(f"import subprocess, sys\nsubprocess.Popen([sys.executable, {str(child)!r}]).wait()\n")
    write_pipeline(project, {"id": "c", "name": "C", "type": "check", "run": f'"{sys.executable}" "{parent}"'})
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: runner.snapshot(rid)["steps"][0]["status"] == "run")
    await asyncio.sleep(0.5)  # the parent has started its child
    await runner.stop(rid)
    await asyncio.sleep(2.5)
    assert not marker.exists()


async def test_start_refuses_when_agent_is_not_found(tmp_home, project):
    class Missing(FakeProvider):
        def available(self):
            return False, "claude not on PATH"

    r = make_runner(tmp_home, Missing({}))
    try:
        with pytest.raises(ValueError, match="Claude Code not found: claude not on PATH"):
            await r.start(project, PIPE, "t", None)
        assert r.store.runs(project) == []
    finally:
        await r.close()


# ---- resume ----

async def test_resume_from_failed_agent_reruns_that_step(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b"), ACTION)
    fake.script = {"b": [StepResult(False, "s-b", 0.01, 5, "", error="boom")]}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "failed")
    assert runner.resume_station(rid) == {"id": "b", "no": "02", "name": "B"}
    fake.script = {}
    await runner.resume_from(rid)
    await until(lambda: status(runner, rid) == "done")
    assert [(r.step_id, r.resume_session) for r in fake.requests] == [("a", None), ("b", None), ("b", "s-b"), ("m", None)]
    ev = [e for e in runner.store.events(rid) if e.kind == "resumed"]
    assert ev[0].actor == "you" and ev[0].step_id == "b" and ev[0].data == {"from": "b"}


def _checkpoints(home, rid):
    with sqlite3.connect(home / "checkpoints.sqlite") as c:
        return c.execute("SELECT COUNT(*) FROM checkpoints WHERE thread_id=?", (str(rid),)).fetchone()[0]


async def test_active_run_keeps_every_checkpoint_and_done_run_keeps_none(runner, project, fake, tmp_home):
    rid = await runner.start(project, PIPE, "t", None)
    gate = await until(lambda: ask_of(runner, rid, "gate"))
    held = _checkpoints(tmp_home, rid)
    assert held > 1
    await runner._sweep_checkpoints()  # never touches an active run
    assert _checkpoints(tmp_home, rid) == held
    await runner.answer(rid, gate["ask_id"], "approve")
    await until(lambda: status(runner, rid) == "done")
    assert _checkpoints(tmp_home, rid) == 0  # cleaned before the status flips


async def test_sweep_cleans_runs_that_ended_without_cleanup(runner, project, fake, tmp_home, monkeypatch):
    async def skip(run_id, status):
        pass

    clean = runner._clean_checkpoints
    monkeypatch.setattr(runner, "_clean_checkpoints", skip)
    write_pipeline(project, agent("a"), agent("b"), ACTION)
    fake.script = {"b": [StepResult(False, "s-b", 0.01, 5, "", error="boom")]}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "failed")
    assert _checkpoints(tmp_home, rid) > 1
    monkeypatch.setattr(runner, "_clean_checkpoints", clean)
    runner._runs.pop(rid, None)
    await runner._sweep_checkpoints()
    assert _checkpoints(tmp_home, rid) == 1  # failed: the latest stays for Resume


async def test_failed_run_resumes_after_prune(runner, project, fake, tmp_home):
    write_pipeline(project, agent("a"), agent("b"), ACTION)
    fake.script = {"b": [StepResult(False, "s-b", 0.01, 5, "", error="boom")]}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "failed")
    assert _checkpoints(tmp_home, rid) == 1  # failed keeps its latest
    fake.script = {}
    await runner.resume_from(rid)
    await until(lambda: status(runner, rid) == "done")
    assert [(r.step_id, r.resume_session) for r in fake.requests] == [("a", None), ("b", None), ("b", "s-b"), ("m", None)]


async def test_a_failing_prune_still_releases_the_slot(runner, project, fake, monkeypatch):
    async def boom(run_id, status):
        raise OSError("database is locked")

    monkeypatch.setattr(runner, "_clean_checkpoints", boom)
    write_pipeline(project, agent("a"), agent("b"), ACTION)
    fake.script = {"b": [StepResult(False, "s-b", 0.01, 5, "", error="boom")]}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "failed")
    fake.script = {}
    await runner.resume_from(rid)
    await until(lambda: status(runner, rid) == "done")


async def test_resume_from_failed_check_retries_the_check(runner, project, fake, tmp_path):
    flag = tmp_path / "ok"
    chk = tmp_path / "chk.py"
    chk.write_text(f"import pathlib, sys\nsys.exit(0 if pathlib.Path({str(flag)!r}).exists() else 1)\n")
    write_pipeline(project, agent("a"), {"id": "c", "name": "C", "type": "check", "run": f'"{sys.executable}" "{chk}"'})
    rid = await runner.start(project, PIPE, "t", None)
    ask = await until(lambda: ask_of(runner, rid, "check_failed"))
    await runner.answer(rid, ask["ask_id"], "stop")
    await until(lambda: status(runner, rid) == "failed")
    assert runner.resume_station(rid)["id"] == "c"
    flag.touch()
    await runner.resume_from(rid)
    await until(lambda: status(runner, rid) == "done")
    assert [r.step_id for r in fake.requests] == ["a"]  # the agent before the check is not re-run


async def test_resume_from_refuses_unless_failed(runner, project, fake):
    write_pipeline(project, agent("a"))
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "done")
    assert runner.resume_station(rid) is None
    with pytest.raises(ValueError, match="^Only a failed run can be resumed.$"):
        await runner.resume_from(rid)
    assert status(runner, rid) == "done"


async def test_resume_from_busy_slot_is_refused(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b"))
    write_pipeline(project, agent("a"), GATE, file=".claude/pipelines/q.yaml")
    fake.script = {"b": [StepResult(False, "s-b", 0.0, 0, "", error="boom")]}
    r1 = await runner.start(project, PIPE, "one", None)
    await until(lambda: status(runner, r1) == "failed")
    fake.script = {}
    r2 = await runner.start(project, ".claude/pipelines/q.yaml", "two", None)
    gate = await until(lambda: ask_of(runner, r2, "gate"))
    with pytest.raises(ValueError, match="^Another run is using this folder or branch. Resume when it finishes.$"):
        await runner.resume_from(r1)
    assert status(runner, r1) == "failed" and runner.snapshot(r1)["queue_position"] == 0
    await runner.answer(r2, gate["ask_id"], "approve")
    await until(lambda: status(runner, r2) == "done")
    await asyncio.sleep(0.1)
    assert status(runner, r1) == "failed"  # the refused resume left nothing queued behind r2


async def test_resume_after_restart(tmp_home, project):
    write_pipeline(project, agent("a"), agent("b"), ACTION)
    fa = FakeProvider({"b": [StepResult(False, "s-b", 0.0, 0, "", error="boom")]})
    a = make_runner(tmp_home, fa)
    rid = await a.start(project, PIPE, "t", None)
    await until(lambda: a.store.get_run(rid).status == "failed")
    await a.close()

    fb = FakeProvider({})
    b = make_runner(tmp_home, fb)
    try:
        await b.recover()
        await asyncio.sleep(0.1)
        assert b.store.get_run(rid).status == "failed" and fb.requests == []
        await b.resume_from(rid)
        await until(lambda: b.store.get_run(rid).status == "done")
        assert [(r.step_id, r.resume_session) for r in fb.requests] == [("b", "s-b"), ("m", None)]
    finally:
        await b.close()


async def test_run_again_starts_a_new_run(runner, project, fake):
    r1 = await runner.start(project, PIPE, "again", None, budget_usd=2.0)
    gate = await until(lambda: ask_of(runner, r1, "gate"))
    await runner.answer(r1, gate["ask_id"], "approve")
    await until(lambda: status(runner, r1) == "done")
    r2 = await runner.run_again(r1)
    assert r2 != r1
    one, two = runner.store.get_run(r1), runner.store.get_run(r2)
    assert (two.title, two.pipeline_file, two.branch) == (one.title, one.pipeline_file, one.branch)
    assert two.budget_usd == pytest.approx(5.0)
    await until(lambda: ask_of(runner, r2, "gate"))
    with pytest.raises(ValueError, match="^The run is still going.$"):
        await runner.run_again(r2)


async def test_budget_asked_by_both_branches_leaves_no_stale_card(runner, project, fake):
    write_pipeline(project, agent("a"), {"parallel": [agent("b"), agent("c")]})
    fake.script = {"a": [StepResult(True, "s-a", 0.12, 10, "ok")], "c": [MVN]}
    rid = await runner.start(project, PIPE, "t", None, budget_usd=0.10)
    await until(lambda: len([p for p in runner.snapshot(rid)["pending"] if p["kind"] == "budget"]) == 2)
    first = runner.snapshot(rid)["pending"][0]
    await runner.answer(rid, first["ask_id"], "raise")
    await until(lambda: ask_of(runner, rid, "permission"))
    assert [p["kind"] for p in runner.snapshot(rid)["pending"]] == ["permission"]
    decisions = {e.data["ask_id"]: e.data["decision"] for e in runner.store.events(rid) if e.kind == "answer"}
    assert sorted(decisions.values()) == ["expired", "raise"]


async def test_message_during_permission_ask_is_held_until_you_answer(runner, project, fake):
    fake.script = {"a": [MVN, AgentEvent("text", {"text": "ran it"})]}
    rid = await runner.start(project, PIPE, "t", None)
    perm = await until(lambda: ask_of(runner, rid, "permission"))
    await runner.message(rid, "a", "skip that, use gradle")
    assert fake.steered == [] and ask_of(runner, rid, "permission")["ask_id"] == perm["ask_id"]  # the ask stays open
    assert [e.data for e in runner.store.events(rid) if e.kind == "message"] == [{"text": "skip that, use gradle", "held": True}]
    await runner.answer(rid, perm["ask_id"], "allow_once")
    await until(lambda: fake.steered == [("a", "skip that, use gradle")])  # delivered once the agent moved on
    assert [e.data for e in runner.store.events(rid) if e.kind == "delivered"] == [{"count": 1}]
    assert "expired" not in [e.data["decision"] for e in runner.store.events(rid) if e.kind == "answer"]


async def test_held_message_the_step_never_heard_is_reported(runner, project, fake):
    fake.script = {"a": [MVN]}  # nothing after the ask: the step ends as soon as you answer
    rid = await runner.start(project, PIPE, "t", None)
    perm = await until(lambda: ask_of(runner, rid, "permission"))
    await runner.message(rid, "a", "use gradle")
    await runner.answer(rid, perm["ask_id"], "allow_once")
    await until(lambda: any(e.kind == "undelivered" for e in runner.store.events(rid)))
    assert fake.steered == []


async def test_stopped_permission_ask_is_expired_not_left_open(runner, project, fake):
    fake.script = {"a": [MVN]}
    rid = await runner.start(project, PIPE, "t", None)
    perm = await until(lambda: ask_of(runner, rid, "permission"))
    await runner.stop(rid)
    assert status(runner, rid) == "stopped" and runner.snapshot(rid)["pending"] == []
    answers = [e.data for e in runner.store.events(rid) if e.kind == "answer"]
    assert answers == [{"ask_id": perm["ask_id"], "decision": "expired", "note": None}]


def sibling(project, name="fe"):
    d = project.parent / name
    d.mkdir(exist_ok=True)
    return d.resolve()


async def test_step_gets_only_its_named_linked_folders(runner, project, fake):
    fe, other = sibling(project, "fe"), sibling(project, "other")
    set_access(runner.store, project, fe, "read")
    set_access(runner.store, project, other, "rw")
    write_pipeline(project, agent("a", linked_folders=["fe", "ghost"]), agent("b"))
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "done")
    a, b = fake.requests
    assert [(f.path, f.access) for f in a.folders] == [(fe, "read")] and b.folders == []
    notes = [e.data["text"] for e in runner.store.events(rid) if e.kind == "text"]
    assert notes == ["Linked folder ghost is not set up in project settings, so this step runs without it."]


async def test_folder_always_saves_access_for_later_steps(runner, project, fake):
    fe = sibling(project)
    set_access(runner.store, project, fe, "ask")
    write_pipeline(project, agent("a", linked_folders=["fe"]), agent("b", linked_folders=["fe"]))
    fake.script = {"a": [FolderAsk("a", LinkedFolder(fe, "../fe", "ask", "Added by you"), False, "Read")]}
    rid = await runner.start(project, PIPE, "t", None)
    ask = await until(lambda: ask_of(runner, rid, "folder"))
    assert ask["payload"] == {"path": "../fe", "name": "fe", "write": False, "tool": "Read",
                              "source": "Added by you", "quote": None}
    assert status(runner, rid) == "waiting"
    assert runner.summary(rid)["ask"]["write"] is False  # M4: home and alerts can say read or change
    await runner.answer(rid, ask["ask_id"], "always")
    await until(lambda: status(runner, rid) == "done")
    assert [x.access for x in linked_folders(runner.store, project)] == ["read"]
    assert fake.requests[1].folders[0].access == "read"
    assert not (project / ".claude" / "settings.local.json").exists()  # nothing written into the project


async def test_message_during_folder_ask_is_held_until_you_answer(runner, project, fake):
    fe = sibling(project)
    set_access(runner.store, project, fe, "ask")
    write_pipeline(project, agent("a", linked_folders=["fe"]), GATE)
    fake.script = {"a": [FolderAsk("a", LinkedFolder(fe, "../fe", "ask", "Added by you"), False, "Read"),
                         AgentEvent("text", {"text": "read it"})]}
    rid = await runner.start(project, PIPE, "t", None)
    ask = await until(lambda: ask_of(runner, rid, "folder"))
    await runner.message(rid, "a", "skip the frontend")
    assert ask_of(runner, rid, "folder")["ask_id"] == ask["ask_id"]
    await runner.answer(rid, ask["ask_id"], "allow_once")
    await until(lambda: fake.steered == [("a", "skip the frontend")])


async def test_unnamed_never_and_read_folders_are_fenced_in_steps_and_follow_ups(runner, project, fake, monkeypatch):
    """I1: a step that names no folder still gets the project's never and read-only folders to enforce."""
    nv, ro, rw, ak = (sibling(project, n) for n in ("nv", "ro", "rw", "ak"))
    for f, a in ((nv, "never"), (ro, "read"), (rw, "rw"), (ak, "ask")):
        set_access(runner.store, project, f, a)
    fake.script = {"a": [StepResult(True, "sess-a", 0.0, 0, "ok")]}
    write_pipeline(project, agent("a", linked_folders=["ro"]), GATE)
    seen = []
    orig = fake.follow_up

    async def spy(session_id, cwd, text, on_event, folders=(), **_):
        seen.append(list(folders))
        return await orig(session_id, cwd, text, on_event)

    monkeypatch.setattr(fake, "follow_up", spy)
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: ask_of(runner, rid, "gate"))
    [a] = fake.requests
    assert [f.path for f in a.folders] == [ro] and [f.path for f in a.fenced] == [nv]
    await runner.follow_up(rid, "a", "why?")
    assert [[(f.path, f.access) for f in fs] for fs in seen] == [[(nv, "never"), (ro, "read")]]



async def test_folder_always_saves_a_relative_folder_against_the_project(runner, project, fake, monkeypatch, tmp_path):
    """M6: demo's ../broker-frontend is saved next to the project, not next to the server's working folder."""
    fe = sibling(project)
    monkeypatch.chdir(tmp_path)
    write_pipeline(project, agent("a"))
    fake.script = {"a": [FolderAsk("a", LinkedFolder(Path("../fe"), "../fe", "ask", "Added by you"), True, "Edit")]}
    rid = await runner.start(project, PIPE, "t", None)
    ask = await until(lambda: ask_of(runner, rid, "folder"))
    await runner.answer(rid, ask["ask_id"], "always")
    await until(lambda: status(runner, rid) == "done")
    assert [(x.path, x.access) for x in linked_folders(runner.store, project)] == [(fe, "rw")]


async def test_agent_prompt_carries_the_run_title(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b"))
    rid = await runner.start(project, PIPE, "BRK-1482 Fee cap", None)
    await until(lambda: status(runner, rid) == "done")
    assert [r.prompt for r in fake.requests] == ["Run: BRK-1482 Fee cap\n\ndo a", "Run: BRK-1482 Fee cap\n\ndo b"]


INPUT_FIELDS = [{"id": "jira", "label": "Jira", "kind": "text"}, {"id": "docs", "label": "Docs", "kind": "files"}]


def with_inputs(project):
    f = project / PIPE
    d = yaml.safe_load(f.read_text(encoding="utf-8"))
    d["inputs"] = INPUT_FIELDS
    f.write_text(yaml.safe_dump(d), encoding="utf-8")


async def test_start_copies_picked_files_and_stores_inputs(tmp_home, fake, project, tmp_path):
    from workbench.inputs import inputs_dir
    with_inputs(project)
    f = tmp_path / "spec.pdf"
    f.write_bytes(b"pdf")
    r = make_runner(tmp_home, fake)
    try:
        r.picked = {str(f.resolve())}
        rid = await r.start(project, PIPE, "t", None, inputs={"jira": " X-1 ", "docs": [str(f)]})
        got = r.store.get_run(rid).inputs
        copy = inputs_dir(tmp_home, rid) / "spec.pdf"
        assert got == {"jira": "X-1", "docs": [str(copy.resolve())]}
        assert copy.read_bytes() == b"pdf"
    finally:
        await r.close()


async def test_start_refuses_unpicked_missing_or_large_files(tmp_home, fake, project, tmp_path, monkeypatch):
    from workbench import inputs
    from workbench.inputs import InputError
    with_inputs(project)
    ok, big = tmp_path / "ok.txt", tmp_path / "big.txt"
    ok.write_text("x")
    big.write_text("xx")
    monkeypatch.setattr(inputs, "FILE_LIMIT", 1)
    r = make_runner(tmp_home, fake)
    try:
        r.picked = {str(ok.resolve()), str(big.resolve()), str((tmp_path / "gone.txt").resolve())}
        for name in ("ok.txt", "gone.txt", "big.txt", "never-picked.txt"):
            if name == "ok.txt":
                r.picked.discard(str(ok.resolve()))  # not picked
            with pytest.raises(InputError):
                await r.start(project, PIPE, "t", None, inputs={"docs": [str(tmp_path / name)]})
        assert r.store.recent_runs(5) == []
        assert not (tmp_home / "runs").exists()
    finally:
        await r.close()


async def test_run_again_copies_inputs_into_the_new_run(tmp_home, fake, project, tmp_path):
    from workbench.inputs import inputs_dir
    with_inputs(project)
    f = tmp_path / "spec.pdf"
    f.write_bytes(b"pdf")
    r = make_runner(tmp_home, fake)
    try:
        r.picked = {str(f.resolve())}
        rid = await r.start(project, PIPE, "t", None, inputs={"docs": [str(f)]})
        r.store.set_status(rid, "done")
        r.picked.clear()
        new = await r.run_again(rid)
        old_doc = Path(r.store.get_run(rid).inputs["docs"][0])
        new_doc = Path(r.store.get_run(new).inputs["docs"][0])
        assert new_doc.parent == inputs_dir(tmp_home, new).resolve() and new_doc.read_bytes() == b"pdf"
        assert old_doc.exists()
    finally:
        await r.close()


JIRA = {"id": "jira", "label": "Jira ticket", "kind": "text"}
DEPTH_STEP = {"id": "i", "name": "I", "type": "input", "fields": [{"id": "depth", "label": "Review depth", "kind": "text"}]}


def write_with_inputs(project, *steps, inputs=(JIRA,)):
    f = project / PIPE
    f.write_text(yaml.safe_dump({"name": "T", "inputs": list(inputs), "steps": list(steps)}), encoding="utf-8")


async def test_input_values_reach_later_prompts(tmp_home, fake, project):
    write_with_inputs(project, agent("a"), DEPTH_STEP, agent("b"))
    r = make_runner(tmp_home, fake)
    try:
        rid = await r.start(project, PIPE, "T", None, inputs={"jira": "ABC-1"})
        ask = await until(lambda: ask_of(r, rid, "input"))
        assert ask["step_id"] == "i" and ask["payload"]["values"] == {}
        assert [s["status"] for s in r.snapshot(rid)["steps"]] == ["done", "ask", "wait"]
        await r.answer(rid, ask["ask_id"], "submit", values={"depth": "Low"})
        await until(lambda: status(r, rid) == "done")
        assert fake.requests[0].prompt == "Run: T\nInputs:\n- Jira ticket: ABC-1\n\ndo a"
        assert fake.requests[-1].prompt == "Run: T\nInputs:\n- Jira ticket: ABC-1\n- Review depth: Low\n\ndo b"
        ev = [e for e in r.store.events(rid) if e.kind in ("input", "answer")]
        assert [(e.kind, e.data.get("values")) for e in ev] == [("input", {"depth": "Low"}), ("answer", {"depth": "Low"})]
        assert r.snapshot(rid)["steps"][1]["status"] == "done"
    finally:
        await r.close()


async def test_step_before_input_sees_only_start_inputs(tmp_home, fake, project):
    write_with_inputs(project, agent("a"), DEPTH_STEP, agent("b"), inputs=())
    r = make_runner(tmp_home, fake)
    try:
        rid = await r.start(project, PIPE, "T", None)
        await until(lambda: ask_of(r, rid, "input"))
        assert [q.prompt for q in fake.requests] == ["Run: T\n\ndo a"]
    finally:
        await r.close()


async def test_answer_input_with_bad_values_keeps_the_ask_open(tmp_home, fake, project):
    from workbench.inputs import InputError
    write_with_inputs(project, DEPTH_STEP, agent("b"), inputs=())
    r = make_runner(tmp_home, fake)
    try:
        rid = await r.start(project, PIPE, "T", None)
        ask = await until(lambda: ask_of(r, rid, "input"))
        with pytest.raises(InputError) as e:
            await r.answer(rid, ask["ask_id"], "submit", values={"nope": "x"})
        assert e.value.field == "nope"
        assert ask_of(r, rid, "input") == ask
    finally:
        await r.close()


async def test_resubmit_replaces_values_and_old_copies(tmp_home, fake, project, tmp_path):
    from workbench.inputs import inputs_dir
    files_step = {"id": "i", "name": "I", "type": "input", "fields": [{"id": "docs", "label": "Docs", "kind": "files"}]}
    write_with_inputs(project, files_step, {"id": "g", "name": "G", "type": "gate", "on_send_back": "i"},
                      agent("b"), inputs=())
    one, two = tmp_path / "one.txt", tmp_path / "two.txt"
    one.write_text("1")
    two.write_text("2")
    r = make_runner(tmp_home, fake)
    try:
        r.picked = {str(one.resolve()), str(two.resolve())}
        rid = await r.start(project, PIPE, "T", None)
        ask = await until(lambda: ask_of(r, rid, "input"))
        await r.answer(rid, ask["ask_id"], "submit", values={"docs": [str(one)]})
        first = inputs_dir(tmp_home, rid) / "one.txt"
        assert first.read_text() == "1"
        gate = await until(lambda: ask_of(r, rid, "gate"))
        await r.answer(rid, gate["ask_id"], "send_back", "other file")
        ask = await until(lambda: ask_of(r, rid, "input"))
        assert ask["payload"]["values"] == {"docs": [str(first.resolve())]}
        await r.answer(rid, ask["ask_id"], "submit", values={"docs": [str(two)]})
        gate = await until(lambda: ask_of(r, rid, "gate"))
        await r.answer(rid, gate["ask_id"], "approve")
        await until(lambda: status(r, rid) == "done")
        second = (inputs_dir(tmp_home, rid) / "two.txt").resolve()
        assert not first.exists() and second.read_text() == "2"
        assert fake.requests[-1].prompt == f"Run: T\nInputs:\n- Docs (read-only copies): {second}\n\ndo b"
    finally:
        await r.close()


async def test_input_ask_survives_restart(tmp_home, project):
    write_with_inputs(project, agent("a"), DEPTH_STEP, agent("b"), inputs=())
    a = make_runner(tmp_home, FakeProvider({}))
    rid = await a.start(project, PIPE, "T", None)
    ask = await until(lambda: ask_of(a, rid, "input"))
    await a.close()
    fb = FakeProvider({})
    b = make_runner(tmp_home, fb)
    try:
        await b.recover()
        assert b.snapshot(rid)["pending"] == [ask]
        assert ask["payload"]["fields"][0]["id"] == "depth"
        await b.answer(rid, ask["ask_id"], "submit", values={"depth": "Low"})
        await until(lambda: b.store.get_run(rid).status == "done")
        assert [q.prompt for q in fb.requests] == ["Run: T\nInputs:\n- Review depth: Low\n\ndo b"]
    finally:
        await b.close()


async def test_state_without_values_builds_the_plain_prompt(runner, project, fake):
    from workbench.engine.runner import _Run
    from workbench.pipeline import load_pipeline
    write_pipeline(project, agent("a"))
    rid = runner.store.create_run(project, PIPE, "T", "k", None, 5.0)
    r = _Run(rid, project, load_pipeline(project / PIPE), project, "k", None)
    r.may_run.set()
    runner._runs[rid] = r
    await runner._steps.agent(r.pipeline.steps[0], {"run_id": rid, "status": {}, "sessions": {}, "rework": 0,
                                                   "note": None})
    assert fake.requests[0].prompt == "Run: T\n\ndo a"


async def test_inputs_folder_is_a_read_only_folder_for_steps(tmp_home, fake, project, tmp_path):
    from workbench.inputs import inputs_dir
    with_inputs(project)
    f = tmp_path / "spec.pdf"
    f.write_bytes(b"pdf")
    r = make_runner(tmp_home, fake)
    try:
        r.picked = {str(f.resolve())}
        rid = await r.start(project, PIPE, "t", None, inputs={"docs": [str(f)]})
        await until(lambda: fake.requests)
        d = inputs_dir(tmp_home, rid).resolve()
        assert LinkedFolder(d, str(d), "read", "Run inputs") in fake.requests[0].folders
    finally:
        await r.close()


QS = [{"question": "Colour?", "header": "Colour", "options": [{"label": "Red"}, {"label": "Blue"}], "multiSelect": True}]


async def test_question_card_round_trip(tmp_home, fake, project):
    r = make_runner(tmp_home, fake)
    try:
        fake.script = {"a": [QuestionAsk("a", QS)]}
        rid = await r.start(project, PIPE, "t", None)
        q = await until(lambda: ask_of(r, rid, "question"))
        assert q["payload"] == {"questions": QS}
        await r.answer(rid, q["ask_id"], "answer", values={"Colour?": "Red, Blue"})
        await until(lambda: ask_of(r, rid, "gate"))
        assert fake.answers == [{"Colour?": "Red, Blue"}]
    finally:
        await r.close()


async def test_question_skip_returns_none(tmp_home, fake, project):
    r = make_runner(tmp_home, fake)
    try:
        fake.script = {"a": [QuestionAsk("a", QS)]}
        rid = await r.start(project, PIPE, "t", None)
        q = await until(lambda: ask_of(r, rid, "question"))
        await r.answer(rid, q["ask_id"], "skip")
        await until(lambda: ask_of(r, rid, "gate"))
        assert fake.answers == [None]
    finally:
        await r.close()


async def test_question_answers_must_cover_every_question(tmp_home, fake, project):
    r = make_runner(tmp_home, fake)
    try:
        fake.script = {"a": [QuestionAsk("a", QS)]}
        rid = await r.start(project, PIPE, "t", None)
        q = await until(lambda: ask_of(r, rid, "question"))
        for bad in [{}, None, {"Colour?": " "}, {"Colour?": "Red", "Size?": "L"}, {"Size?": "L"}]:
            with pytest.raises(ValueError):
                await r.answer(rid, q["ask_id"], "answer", values=bad)
        assert ask_of(r, rid, "question") is not None
    finally:
        await r.close()


async def test_question_ask_expires_on_restart_and_step_resumes(tmp_home, project):
    fa = FakeProvider({"a": [AgentEvent("session", {"session_id": "s1"}), QuestionAsk("a", QS)]})
    a = make_runner(tmp_home, fa)
    rid = await a.start(project, PIPE, "t", None)
    q = await until(lambda: ask_of(a, rid, "question"))
    await a.close()
    fb = FakeProvider({})
    b = make_runner(tmp_home, fb)
    try:
        await b.recover()
        await until(lambda: ask_of(b, rid, "gate"))
        assert [(x.step_id, x.resume_session) for x in fb.requests] == [("a", "s1")]
        assert {"ask_id": q["ask_id"], "decision": "expired", "note": None} in [
            e.data for e in b.store.events(rid) if e.kind == "answer"]
    finally:
        await b.close()


async def test_parallel_steps_each_get_their_own_question_card(tmp_home, fake, project):
    write_pipeline(project, {"parallel": [agent("a"), agent("b")]})
    r = make_runner(tmp_home, fake)
    try:
        fake.script = {"a": [QuestionAsk("a", QS)], "b": [QuestionAsk("b", QS)]}
        rid = await r.start(project, PIPE, "t", None)
        await until(lambda: len([p for p in r.snapshot(rid)["pending"] if p["kind"] == "question"]) == 2)
        for p in r.snapshot(rid)["pending"]:
            await r.answer(rid, p["ask_id"], "answer", values={"Colour?": "Red"})
        await until(lambda: r.store.get_run(rid).status == "done")
        assert fake.answers == [{"Colour?": "Red"}] * 2
    finally:
        await r.close()


async def _resubmit(r, rid, first, second):
    ask = await until(lambda: ask_of(r, rid, "input"))
    await r.answer(rid, ask["ask_id"], "submit", values=first)
    gate = await until(lambda: ask_of(r, rid, "gate"))
    await r.answer(rid, gate["ask_id"], "send_back", "again")
    ask = await until(lambda: ask_of(r, rid, "input"))
    await r.answer(rid, ask["ask_id"], "submit", values=second)
    gate = await until(lambda: ask_of(r, rid, "gate"))
    await r.answer(rid, gate["ask_id"], "approve")
    await until(lambda: status(r, rid) == "done")


async def test_resubmit_with_a_cleared_field_drops_it_from_later_prompts(tmp_home, fake, project):
    step = {"id": "i", "name": "I", "type": "input", "fields": [
        {"id": "depth", "label": "Depth", "kind": "text"}, {"id": "notes", "label": "Notes", "kind": "text"}]}
    write_with_inputs(project, step, {"id": "g", "name": "G", "type": "gate", "on_send_back": "i"},
                      agent("b"), inputs=())
    r = make_runner(tmp_home, fake)
    try:
        rid = await r.start(project, PIPE, "T", None)
        await _resubmit(r, rid, {"depth": "Low", "notes": "x"}, {"depth": "High"})
        assert fake.requests[-1].prompt == "Run: T\nInputs:\n- Depth: High\n\ndo b"
    finally:
        await r.close()


async def test_resubmit_with_a_cleared_files_field_leaves_no_old_copy(tmp_home, fake, project, tmp_path):
    from workbench.inputs import inputs_dir
    step = {"id": "i", "name": "I", "type": "input", "fields": [{"id": "docs", "label": "Docs", "kind": "files"}]}
    write_with_inputs(project, step, {"id": "g", "name": "G", "type": "gate", "on_send_back": "i"},
                      agent("b"), inputs=())
    one = tmp_path / "one.txt"
    one.write_text("1")
    r = make_runner(tmp_home, fake)
    try:
        r.picked = {str(one.resolve())}
        rid = await r.start(project, PIPE, "T", None)
        await _resubmit(r, rid, {"docs": [str(one)]}, {})
        assert not (inputs_dir(tmp_home, rid) / "one.txt").exists()
        assert fake.requests[-1].prompt == "Run: T\n\ndo b"
    finally:
        await r.close()


async def test_copy_failure_at_start_leaves_no_run_and_no_folder(tmp_home, fake, project, tmp_path, monkeypatch):
    import shutil
    from workbench.inputs import InputError, inputs_dir
    with_inputs(project)
    f = tmp_path / "spec.pdf"
    f.write_bytes(b"pdf")

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(shutil, "copy2", boom)
    r = make_runner(tmp_home, fake)
    try:
        r.picked = {str(f.resolve())}
        with pytest.raises(InputError) as e:
            await r.start(project, PIPE, "t", None, inputs={"docs": [str(f)]})
        assert e.value.field == "docs"
        assert r.store._q("SELECT id FROM runs") == []
        assert not inputs_dir(tmp_home, 1).parent.exists()
    finally:
        await r.close()


async def test_start_returns_before_the_worktree_is_made(runner, project, fake, monkeypatch):
    import threading
    import workbench.engine.runner as runner_mod
    gate = threading.Event()
    real = runner_mod.ensure_slot
    monkeypatch.setattr(runner_mod, "ensure_slot", lambda slot, proj: (gate.wait(10), real(slot, proj)))
    write_pipeline(project, agent("a"))
    rid = await asyncio.wait_for(runner.start(project, PIPE, "t", None), 2)  # git worktree add can take long
    assert status(runner, rid) == "queued" and fake.requests == []
    gate.set()
    await until(lambda: status(runner, rid) == "done")



async def test_step_model_reaches_provider_and_snapshot(runner, project, fake):
    write_pipeline(project, agent("a", model="opus"), agent("b"))
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "done")
    assert {r.step_id: r.model for r in fake.requests} == {"a": "opus", "b": None}
    assert [s["model"] for s in runner.snapshot(rid)["steps"]] == ["opus", None]


async def test_stage_reaches_snapshot(runner, project, fake):
    write_pipeline(project, agent("a", stage="Plan"), agent("b"))
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "done")
    assert [s["stage"] for s in runner.snapshot(rid)["steps"]] == ["Plan", None]


async def test_resume_says_run_again_for_a_sibling_cut_off_by_the_failure(runner, project, fake):
    # live 2026-11-30: Write tests re-ran after Resume but sent no "run", so the graph showed it at 0:00
    write_pipeline(project, {"parallel": [agent("a"), agent("b")]}, ACTION)
    fake.delay = 0.02  # b is still working when a fails
    fake.script = {"a": [StepResult(False, "s-a", 0.01, 5, "", error="boom")],
                   "b": [AgentEvent("text", {"text": "."})] * 10}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "failed")
    fake.script, fake.delay = {}, 0.0
    n = len(runner.store.events(rid))
    await runner.resume_from(rid)
    await until(lambda: status(runner, rid) == "done")
    ran = [e.step_id for e in runner.store.events(rid)[n:] if e.kind == "step_status" and e.data["status"] == "run"]
    assert {"a", "b"} <= set(ran)


async def test_a_continuing_step_resumes_the_last_session_of_the_same_agent(runner, project, fake):
    fake.script = {k: [StepResult(True, f"sess-{k}", 0.0, 0, "ok")] for k in "abcd"}
    fake.script["c"] = [StepResult(True, "sess-a", 0.0, 0, "ok")]  # a resumed session keeps its id
    write_pipeline(project, agent("a"), agent("b", agent="codex"), agent("c", session="continue", context="lean"),
                   agent("d"), GATE, context="project")
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: ask_of(runner, rid, "gate"))
    got = {r.step_id: (r.resume_session, r.context) for r in fake.requests}
    assert got == {"a": (None, "project"), "b": (None, "project"), "c": ("sess-a", "lean"), "d": (None, "project")}


async def test_a_continuing_step_with_nothing_earlier_starts_fresh(runner, project, fake):
    write_pipeline(project, agent("a", session="continue"), GATE)
    fake.script = {"a": [StepResult(True, "sess-a", 0.0, 0, "ok")]}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: ask_of(runner, rid, "gate"))
    assert fake.requests[0].resume_session is None


async def test_a_snapshot_reads_each_event_once(runner, project, fake, monkeypatch):
    write_pipeline(project, agent("a"), GATE)
    fake.script = {"a": [StepResult(True, "s", 0.25, 10, "ok")]}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: ask_of(runner, rid, "gate"))
    first = runner.snapshot(rid)
    asked = []
    real = runner.store.events
    monkeypatch.setattr(runner.store, "events", lambda r, after=0: asked.append(after) or real(r, after))
    again = runner.snapshot(rid)
    assert asked and min(asked) > 0  # only what is newer than last time
    assert [(s["status"], s["cost"]) for s in again["steps"]] == [(s["status"], s["cost"]) for s in first["steps"]]
    assert [(s["id"], s["status"]) for s in again["steps"]] == [("a", "done"), ("g", "ask")]


async def test_runs_are_never_traced_to_langsmith(runner, project, fake, monkeypatch):
    """A developer's LANGSMITH_TRACING must not upload run state (which holds their input values)."""
    from langsmith import utils
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "http://127.0.0.1:9")  # never a real server, even if this fails
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    utils.get_env_var.cache_clear()
    seen = []
    real = fake.run_step

    async def run_step(req, on_event, ask):
        seen.append(bool(utils.tracing_is_enabled()))
        return await real(req, on_event, ask)

    monkeypatch.setattr(fake, "run_step", run_step)
    assert utils.tracing_is_enabled()  # outside a run, the setting is the developer's own
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: ask_of(runner, rid, "gate"))
    assert seen == [False]
    utils.get_env_var.cache_clear()


# ---- step outputs and prompt files ----

async def test_output_of_earlier_step_goes_into_prompt(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b", prompt="use {{ a.output }}"))
    fake.script = {"a": [StepResult(True, "s", 0, 0, "x" * 600)]}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "done")
    assert fake.requests[1].prompt.endswith("use " + "x" * 600)
    assert [e.data["text"] for e in runner.store.events(rid) if e.kind == "output"] == ["x" * 600, "done"]


async def test_check_output_can_be_referenced(runner, project, fake):
    write_pipeline(project, {"id": "c", "name": "C", "type": "check", "run": "echo hi"},
                   agent("b", prompt="saw {{ c.output }}"))
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "done")
    assert fake.requests[0].prompt.endswith("saw hi\n")


async def test_output_is_not_expanded_twice(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b", prompt="got {{ a.output }}"))
    fake.script = {"a": [StepResult(True, "s", 0, 0, "{{ a.output }}")]}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "done")
    assert fake.requests[1].prompt.endswith("got {{ a.output }}")


async def test_prompt_file_is_read_when_step_runs(runner, project, fake):
    write_pipeline(project, agent("a"), GATE, {"id": "b", "name": "B", "type": "agent", "prompt_file": "b.md"})
    pf = project / ".claude/pipelines/b.md"
    pf.write_text("first", encoding="utf-8")
    rid = await runner.start(project, PIPE, "t", None)
    gate = await until(lambda: ask_of(runner, rid, "gate"))
    pf.write_text("second", encoding="utf-8")
    await runner.answer(rid, gate["ask_id"], "approve")
    await until(lambda: status(runner, rid) == "done")
    assert fake.requests[1].prompt.endswith("second")


# ---- fix loop ----

# fails on its first run (printing boom), passes from the second
FLAKY = "n=$(cat n 2>/dev/null || echo 0); n=$((n+1)); echo $n > n; [ $n -ge 2 ] || { echo boom; exit 1; }"


def fixcheck(run=FLAKY, **kw):
    return {"id": "c", "name": "C", "type": "check", "run": run, "on_fail": "a", **kw}


async def test_failed_check_sends_output_to_target(runner, project, fake):
    write_pipeline(project, agent("a"), fixcheck())
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) in ("done", "failed"))
    assert status(runner, rid) == "done"
    assert [r.step_id for r in fake.requests] == ["a", "a"]
    second = fake.requests[1]
    assert 'The check "' in second.prompt and "try 1 of 3" in second.prompt and "boom" in second.prompt
    assert second.resume_session == "fake-a"


async def test_fix_loop_stops_at_max_attempts(runner, project, fake):
    write_pipeline(project, agent("a"), {**GATE, "on_send_back": None}, fixcheck(run="echo no; exit 1"))
    rid = await runner.start(project, PIPE, "t", None)
    for _ in range(3):
        gate = await until(lambda: ask_of(runner, rid, "gate"))
        await runner.answer(rid, gate["ask_id"], "approve")
    failed = await until(lambda: ask_of(runner, rid, "check_failed"))
    assert [r.step_id for r in fake.requests] == ["a", "a", "a"]
    await runner.answer(rid, failed["ask_id"], "retry")  # the count starts again: the check loops back once more
    gate = await until(lambda: ask_of(runner, rid, "gate"))
    assert [r.step_id for r in fake.requests] == ["a", "a", "a", "a"]
    await runner.stop(rid)


async def test_fix_note_clears_when_check_passes(runner, project, fake):
    write_pipeline(project, agent("a"), fixcheck(), agent("b"))
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "done")
    assert [r.step_id for r in fake.requests] == ["a", "a", "b"]
    assert "The check" not in fake.requests[2].prompt


async def test_fix_loop_feed_line(runner, project, fake):
    write_pipeline(project, agent("a"), fixcheck(max_attempts=2))
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "done")
    texts = [e.data["text"] for e in runner.store.events(rid) if e.kind == "text"]
    assert "C failed (try 1 of 2). Sent to A with its output." in texts


# ---- re-run from a step ----

def reqs(fake, rid):
    return [r.step_id for r in fake.requests if r.run_id == rid]


async def done_run(runner, project, *steps):
    write_pipeline(project, *steps)
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) in ("done", "failed"))
    return rid


async def test_rerun_from_step_skips_earlier_steps(runner, project, fake):
    fake.script = {"a": [StepResult(True, "sa", 0, 0, "A-OUT")]}
    rid1 = await done_run(runner, project, agent("a"), agent("b", prompt="{{ a.output }}"), agent("d"))
    rid2 = await runner.rerun_from(rid1, "b")
    await until(lambda: status(runner, rid2) == "done")
    assert reqs(fake, rid2) == ["b", "d"]
    assert fake.requests[-2].prompt.endswith("A-OUT")
    row = runner.store.get_run(rid2)
    assert (row.from_run, row.from_step) == (rid1, "b")
    a = runner.snapshot(rid2)["steps"][0]
    assert (a["status"], a["carried_from"], a["cost"]) == ("done", rid1, 0)


async def test_rerun_continues_carried_session(runner, project, fake):
    rid1 = await done_run(runner, project, agent("a"), agent("b", session="continue"))
    rid2 = await runner.rerun_from(rid1, "b")
    await until(lambda: status(runner, rid2) == "done")
    assert fake.requests[-1].resume_session == "fake-a"


async def test_rerun_from_step_in_parallel_group_runs_whole_group(runner, project, fake):
    rid1 = await done_run(runner, project, agent("a"), {"parallel": [agent("b1"), agent("b2")]}, agent("d"))
    rid2 = await runner.rerun_from(rid1, "b2")
    await until(lambda: status(runner, rid2) == "done")
    assert sorted(reqs(fake, rid2)) == ["b1", "b2", "d"]


async def test_rerun_uses_current_pipeline_file(runner, project, fake):
    rid1 = await done_run(runner, project, agent("a"), agent("b"))
    write_pipeline(project, agent("a"), agent("b", prompt="new words"))
    rid2 = await runner.rerun_from(rid1, "b")
    await until(lambda: status(runner, rid2) == "done")
    assert fake.requests[-1].prompt.endswith("new words")


async def test_rerun_refuses_when_earlier_step_not_done(runner, project, fake):
    fake.script = {"a": [StepResult(False, None, 0, 0, "", error="boom")]}
    rid1 = await done_run(runner, project, agent("a"), agent("b"))
    assert status(runner, rid1) == "failed"
    with pytest.raises(ValueError, match="A did not finish in run"):
        await runner.rerun_from(rid1, "b")
    fake.script = {}
    rid_ok = await done_run(runner, project, agent("a"), agent("b"))
    write_pipeline(project, agent("a"), agent("new"), agent("b"))  # a step added before b never ran
    with pytest.raises(ValueError, match="NEW did not finish in run"):
        await runner.rerun_from(rid_ok, "b")


async def test_rerun_refuses_active_run_and_unknown_step(runner, project, fake):
    rid1 = await done_run(runner, project, agent("a"), agent("b"))
    with pytest.raises(ValueError, match="Step zz is not in the pipeline any more."):
        await runner.rerun_from(rid1, "zz")
    write_pipeline(project, agent("a"), GATE, ACTION)
    live = await runner.start(project, PIPE, "t", None)
    await until(lambda: ask_of(runner, live, "gate"))
    with pytest.raises(ValueError, match="The run is still going."):
        await runner.rerun_from(live, "m")
    await runner.stop(live)


async def test_rerun_carries_input_step_values(runner, project, fake):
    inp = {"id": "i", "name": "I", "type": "input", "fields": [{"id": "ticket", "label": "T", "kind": "text"}]}
    write_pipeline(project, inp, agent("b"))
    rid1 = await runner.start(project, PIPE, "t", None)
    ask = await until(lambda: ask_of(runner, rid1, "input"))
    await runner.answer(rid1, ask["ask_id"], "submit", values={"ticket": "PROJ-9"})
    await until(lambda: status(runner, rid1) == "done")
    rid2 = await runner.rerun_from(rid1, "b")
    await until(lambda: status(runner, rid2) == "done")
    assert "PROJ-9" in fake.requests[-1].prompt


async def test_rerun_survives_restart(tmp_home, project, fake):
    r1 = make_runner(tmp_home, fake)
    write_pipeline(project, agent("a"), agent("b"), {**GATE, "on_send_back": None}, agent("d"))
    rid1 = await r1.start(project, PIPE, "t", None)
    gate = await until(lambda: ask_of(r1, rid1, "gate"))
    await r1.answer(rid1, gate["ask_id"], "approve")
    await until(lambda: status(r1, rid1) == "done")
    rid2 = await r1.rerun_from(rid1, "b")
    await until(lambda: ask_of(r1, rid2, "gate"))
    await r1.close()
    r2 = make_runner(tmp_home, fake)
    try:
        await r2.recover()
        gate = await until(lambda: ask_of(r2, rid2, "gate"))
        await asyncio.sleep(0.1)  # as the other restart tests: let the recovered run start waiting on the gate
        await r2.answer(rid2, gate["ask_id"], "approve")
        await until(lambda: status(r2, rid2) == "done")
        assert reqs(fake, rid2) == ["b", "d"]
    finally:
        await r2.close()


# ---- final review fixes ----

async def test_resume_of_failed_rerun_launch_keeps_carried_state(runner, project, fake, monkeypatch):
    inp = {"id": "i", "name": "I", "type": "input", "fields": [{"id": "ticket", "label": "T", "kind": "text"}]}
    write_pipeline(project, inp, agent("b"))
    rid1 = await runner.start(project, PIPE, "t", None)
    ask = await until(lambda: ask_of(runner, rid1, "input"))
    await runner.answer(rid1, ask["ask_id"], "submit", values={"ticket": "PROJ-9"})
    await until(lambda: status(runner, rid1) == "done")
    import workbench.engine.runner as rmod
    real = rmod.ensure_slot
    calls = {"n": 0}

    def flaky(*a):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("worktree failed")
        return real(*a)

    monkeypatch.setattr(rmod, "ensure_slot", flaky)
    rid2 = await runner.rerun_from(rid1, "b")
    await until(lambda: status(runner, rid2) == "failed")
    await runner.resume_from(rid2)
    await until(lambda: status(runner, rid2) == "done")
    assert runner.snapshot(rid2)["steps"][0]["status"] == "done"
    assert "PROJ-9" in fake.requests[-1].prompt


async def test_rerun_with_removed_start_step_says_why(tmp_home, project, fake):
    r1 = make_runner(tmp_home, fake)
    rid1 = await done_run(r1, project, agent("a"), agent("b"))
    rid2 = await r1.rerun_from(rid1, "b")
    await until(lambda: status(r1, rid2) == "done")
    await r1.close()
    write_pipeline(project, agent("a"), agent("c"))
    r2 = make_runner(tmp_home, fake)  # after a restart the run is opened from the pipeline file as it is now
    try:
        with pytest.raises(ValueError, match="Step b is not in the pipeline any more."):
            await r2.follow_up(rid2, "a", "hi")
    finally:
        await r2.close()


async def test_output_in_prompt_is_redacted(runner, project, fake):
    write_pipeline(project, {"id": "c", "name": "C", "type": "check", "run": "echo ANTHROPIC_API_KEY=sk-ant-xyz123"},
                   agent("b", prompt="saw {{ c.output }}"))
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "done")
    assert "sk-ant-xyz123" not in fake.requests[0].prompt




NO_TURN = StepResult(False, "fake-a", 0.0, 0, "", error="The agent did not run: the session ended before any turn.",
                     no_turn=True)


async def test_fix_loop_starts_fresh_when_session_cannot_continue(runner, project, fake):
    write_pipeline(project, agent("a"), fixcheck(max_attempts=2))
    real = fake.run_step
    calls = []

    async def run_step(req, on_event, ask):
        calls.append(req)
        if len(calls) == 2:  # the fix-loop rerun: continuing its session fails before any turn
            fake.requests.append(req)
            return NO_TURN
        return await real(req, on_event, ask)
    fake.run_step = run_step
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) in ("done", "failed"))
    assert status(runner, rid) == "done"
    assert [r.resume_session for r in calls] == [None, "fake-a", None]
    assert "boom" in calls[2].prompt
    lines = [t.get("text") for t in runner.store.transcript(rid, "a")]
    assert "Couldn't continue its earlier session, so it starts a new one with the check's output." in lines


@pytest.mark.parametrize("last, cold, why", [(150_000, False, "150k tokens"), (20_000, True, "past its cache's hour"),
                                             (20_000, False, None)])
async def test_fix_loop_resumes_only_a_cheap_session(runner, project, fake, monkeypatch, last, cold, why):
    from workbench.engine import steps
    monkeypatch.setattr(steps, "CACHE_COLD_S", -1 if cold else 3600)
    fake.script["a"] = [StepResult(True, "fake-a", 0.0, 0, "built\n## Handoff\nall of a",
                                   context={"calls": 2, "first": 30_000, "peak": last, "last": last})]
    write_pipeline(project, agent("a"), fixcheck())
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) in ("done", "failed"))
    assert status(runner, rid) == "done"
    second = fake.requests[1]
    assert "boom" in second.prompt
    lines = [t.get("text") for t in runner.store.transcript(rid, "a")]
    if why:
        assert second.resume_session is None
        assert "Your hand-off from the last round:\nall of a" in second.prompt
        assert f"Its earlier session is {why}, so it starts a new one with the check's output and its own hand-off." in lines
        assert second.prompt in lines  # the transcript shows what the agent got
    else:
        assert second.resume_session == "fake-a" and "hand-off from the last round" not in second.prompt


async def test_continue_step_with_no_turn_still_fails(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b", session="continue"))
    real = fake.run_step

    async def run_step(req, on_event, ask):
        if req.step_id == "b":
            return NO_TURN
        return await real(req, on_event, ask)
    fake.run_step = run_step
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) in ("done", "failed"))
    assert status(runner, rid) == "failed"


async def test_used_up_plan_limit_pauses_the_run_and_the_step_carries_on(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b"))
    fake.script = {"b": [StepResult(False, "s-b", 0.0, 0, "", error="Claude AI usage limit reached")]}
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) == "paused")
    limit = next(e for e in runner.store.events(rid) if e.kind == "limit")
    assert "plan limit is used up" in limit.data["message"] and "press Resume" in limit.data["message"]
    fake.script = {}
    await runner.resume(rid)
    await until(lambda: status(runner, rid) == "done")
    again = [r for r in fake.requests if r.step_id == "b"][1]
    assert again.resume_session == "s-b" and "carry on from where you stopped" in again.prompt


# ---- iterate: another round of a finished run, with what testing found ----

async def test_iterate_runs_on_with_the_findings_in_each_steps_own_session(runner, project, fake):
    rid1 = await done_run(runner, project, agent("a"), agent("b"), agent("d"))
    rid2 = await runner.rerun_from(rid1, "b", "  the login page 500s  ")
    await until(lambda: status(runner, rid2) == "done")
    assert reqs(fake, rid2) == ["b", "d"]
    b, d = [r for r in fake.requests if r.run_id == rid2]
    assert (b.resume_session, d.resume_session) == ("fake-b", "fake-d")
    for r in (b, d):
        assert f"Run {rid1} finished, then testing it found more to do:\nthe login page 500s" in r.prompt
    row1, row2 = runner.store.get_run(rid1), runner.store.get_run(rid2)
    assert row2.branch == row1.branch
    assert any(e.kind == "iterate" and e.data["from"] == rid1 for e in runner.store.events(rid2))


async def test_iterate_needs_findings(runner, project, fake):
    rid1 = await done_run(runner, project, agent("a"), agent("b"))
    with pytest.raises(ValueError, match="Say what testing found"):
        await runner.rerun_from(rid1, "b", "  ")


async def test_plain_rerun_still_starts_fresh_sessions(runner, project, fake):
    rid1 = await done_run(runner, project, agent("a"), agent("b"))
    rid2 = await runner.rerun_from(rid1, "b")
    await until(lambda: status(runner, rid2) == "done")
    assert fake.requests[-1].resume_session is None


async def test_rerun_of_a_failed_run_picks_up_its_work_and_runs_stack(runner, project, fake):
    fake.script = {"b": [StepResult(False, "sb1", 0, 0, "", error="boom 1")]}
    rid1 = await done_run(runner, project, agent("a"), agent("b"))
    fake.script = {"b": [StepResult(False, "sb2", 0, 0, "", error="boom 2")]}
    rid2 = await runner.rerun_from(rid1, "b")
    await until(lambda: status(runner, rid2) == "failed")
    fake.script = {}
    rid3 = await runner.rerun_from(rid2, "b")  # on top of run 2, which was on top of run 1
    await until(lambda: status(runner, rid3) == "done")
    b2, b3 = [r for r in fake.requests if r.step_id == "b"][1:]
    assert (b2.resume_session, b3.resume_session) == ("sb1", "sb2")
    assert f"Run {rid1} stopped before it finished" in b2.prompt and "boom 1" in b2.prompt
    assert f"Run {rid2} stopped before it finished" in b3.prompt
    assert [r.step_id for r in fake.requests if r.run_id == rid3] == ["b"]  # a stays carried from run 1


async def test_send_back_continues_the_targets_own_session(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b"), GATE, ACTION)
    rid = await runner.start(project, PIPE, "t", None)
    gate = await until(lambda: ask_of(runner, rid, "gate"))
    await runner.answer(rid, gate["ask_id"], "send_back", "the button is blue")
    gate2 = await until(lambda: ask_of(runner, rid, "gate"))
    await runner.answer(rid, gate2["ask_id"], "approve")
    await until(lambda: status(runner, rid) == "done")
    a2, b2, m = fake.requests[2:]
    assert (a2.resume_session, b2.resume_session, m.resume_session) == ("fake-a", "fake-b", None)
    assert "Note from review: the button is blue" in a2.prompt


async def test_snapshot_adds_up_what_earlier_rounds_spent(runner, project, fake):
    rid1 = await done_run(runner, project, agent("a"), agent("b"))
    assert runner.snapshot(rid1)["earlier"] is None
    rid2 = await runner.rerun_from(rid1, "b", "x")
    await until(lambda: status(runner, rid2) == "done")
    rid3 = await runner.rerun_from(rid2, "b", "y")
    await until(lambda: status(runner, rid3) == "done")
    r1, r2 = runner.store.get_run(rid1), runner.store.get_run(rid2)
    e = runner.snapshot(rid3)["earlier"]
    assert e == {"runs": 2, "usd": pytest.approx(r1.cost_usd + r2.cost_usd), "tokens": r1.tokens + r2.tokens}


# ---- a new branch in the project folder ----

async def test_start_on_a_new_branch_in_the_project_folder(runner, git_repo, fake):
    write_pipeline(git_repo, agent("a"), GATE)
    rid = await runner.start(git_repo, PIPE, "t", "feat/here", switch="bring")
    await until(lambda: ask_of(runner, rid, "gate"))
    assert fake.requests[0].cwd == git_repo and runner.store.get_run(rid).branch == "feat/here"
    # that run holds the folder: switching it again would pull the files from under it
    with pytest.raises(ValueError, match=f"Run {rid} is using this folder"):
        await runner.start(git_repo, PIPE, "u", "feat/other", switch="bring")
    assert len(runner.store.runs(git_repo)) == 1


async def test_a_steps_context_report_adds_up_across_its_calls(runner, project, fake, monkeypatch):
    def result(first, peak, chars):
        return StepResult(True, "s", 0.0, 1, "ok", context={"calls": 2, "first": first, "peak": peak,
                                                             "largest": [{"name": "Bash", "target": "c", "chars": chars}]})

    fake.script = {"a": [result(40, 90, 5)]}

    async def follow_up(session_id, cwd, text, on_event, folders=(), **kw):
        return result(95, 120, 50)

    monkeypatch.setattr(fake, "follow_up", follow_up)
    write_pipeline(project, agent("a"), GATE)
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: ask_of(runner, rid, "gate"))
    await runner.follow_up(rid, "a", "why?")
    got = next(s for s in runner.snapshot(rid)["steps"] if s["id"] == "a")["context_report"]
    assert (got["calls"], got["first"], got["peak"], [x["chars"] for x in got["largest"]]) == (4, 40, 120, [50, 5])


def test_session_size_is_measured_where_it_last_grew(tmp_path):
    """A send-back to spec resumes the Define session that design and plan grew later, maybe in an earlier run."""
    from types import SimpleNamespace as NS
    from workbench.engine.steps import Steps
    s = Store(tmp_path)
    first = s.create_run(tmp_path, "p.yaml", "t", "k", None, 5.0)
    ctx = lambda n: {"calls": 1, "first": n, "peak": n, "last": n}
    s.append_event(first, "agent", "usage", "spec", {"session": "def", "context": ctx(90_000)})
    s.append_event(first, "agent", "usage", "plan", {"session": "def", "context": ctx(130_000)})
    again = s.create_run(tmp_path, "p.yaml", "t", "k", None, 5.0, from_run=first)
    steps = Steps(NS(store=s))
    assert steps._too_costly(NS(id=again), "spec", "def") == "130k tokens"
    assert steps._too_costly(NS(id=again), "spec", "other") is None


async def test_a_step_sent_a_fix_runs_even_when_it_would_be_skipped(runner, project, fake):
    write_pipeline(project, agent("a", when="false"), fixcheck())
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: status(runner, rid) in ("done", "failed"))
    assert status(runner, rid) == "done"
    assert [r.step_id for r in fake.requests] == ["a"]  # skipped first, then run to fix the check


async def test_a_continuing_step_is_not_sent_the_inputs_again(runner, project, fake):
    write_pipeline(project, agent("a"), agent("b", session="continue"))
    rid = await runner.start(project, PIPE, "Fix login", None)
    await until(lambda: status(runner, rid) in ("done", "failed"))
    a, b = fake.requests
    assert a.prompt.startswith("Run: Fix login") and b.resume_session == "fake-a"
    assert b.prompt == "do b"
