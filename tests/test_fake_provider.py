from pathlib import Path

from workbench.providers.base import AgentEvent, PermissionAsk, StepRequest, StepResult
from workbench.providers.fake import FakeProvider


def req(step="impl", resume=None):
    return StepRequest(1, step, "x", Path("."), [], resume, None)


async def test_fake_provider_emits_and_asks():
    asks, got = [], []
    p = FakeProvider({"impl": [AgentEvent("tool", {"verb": "Read", "target": "a.java", "meta": None, "diff": None}),
                               PermissionAsk("impl", "Bash", {"command": "mvn -q test"}, "Bash(mvn *)"),
                               StepResult(True, "s1", 0.12, 900, "done")]})

    async def ask(a):
        asks.append(a)
        return "allow_once"

    async def on_event(e):
        got.append(e)

    r = await p.run_step(req(), on_event, ask)
    assert r.ok and r.session_id == "s1" and asks[0].rule == "Bash(mvn *)" and got[0].data["verb"] == "Read"
    assert p.requests[0].step_id == "impl" and p.name == "claude-code" and p.available()[0]


async def test_missing_step_gets_default_result():
    p = FakeProvider({})
    r = await p.run_step(req("zzz"), _noop, _noop)
    assert r == StepResult(True, "fake-zzz", 0.0, 0, "done")


async def test_requests_record_resume_session():
    p = FakeProvider({})
    await p.run_step(req(resume="abc"), _noop, _noop)
    assert p.requests[0].resume_session == "abc"


async def test_steer_and_follow_up():
    got = []
    p = FakeProvider({})
    await p.steer(1, "impl", "go left")
    assert p.steered == [("impl", "go left")]

    async def on_event(e):
        got.append(e)

    r = await p.follow_up("s9", Path("."), "more", on_event)
    assert r.ok and got[0].kind == "text"


async def test_cancel_during_run_returns_cancelled():
    p = FakeProvider({"impl": [PermissionAsk("impl", "Bash", {}, "Bash"),
                               StepResult(True, "s1", 0.0, 0, "done")]})

    async def ask(a):
        await p.cancel(1, "impl")
        return "allow_once"

    r = await p.run_step(req(), _noop, ask)
    assert not r.ok and r.error == "cancelled"


async def _noop(*_):
    return "allow_once"
