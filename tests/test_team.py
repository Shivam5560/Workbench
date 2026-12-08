"""Team features: webhooks, the run report, and reviews and hand-offs through a shared database."""
import asyncio
import subprocess
from pathlib import Path

import pytest
import yaml

from workbench import alerts, handoff, report, shared
from workbench.bus import EventBus
from workbench.engine.runner import Runner
from workbench.handoff import Hub, blocks, handed_steps
from workbench.pipeline import parse_pipeline_text
from workbench.providers.fake import FakeProvider
from workbench.slots import SlotLocks
from workbench.store import Event, Store

PIPE = ".claude/pipelines/p.yaml"


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *a], check=True, capture_output=True, text=True).stdout


class WritingFake(FakeProvider):
    """Each agent step leaves <step>.txt in its folder, so the work has to travel through git."""

    async def run_step(self, req, on_event, ask):
        (Path(req.cwd) / f"{req.step_id}.txt").write_text(f"{req.step_id} by run {req.run_id}\n")
        return await super().run_step(req, on_event, ask)


async def until(cond, timeout=20.0):
    for _ in range(int(timeout / 0.02)):
        v = cond()
        if v:
            return v
        await asyncio.sleep(0.02)
    raise AssertionError("condition not met in time")


def agent(i, **kw):
    return {"id": i, "name": i.upper(), "type": "agent", "prompt": f"do {i}", **kw}


# ---- schema and blocks ----

def test_assign_must_be_an_email_and_parallel_steps_share_it():
    with pytest.raises(Exception, match="assign"):
        parse_pipeline_text(yaml.safe_dump({"name": "x", "steps": [agent("a", assign="bob")]}), Path("p.yaml"))
    with pytest.raises(Exception, match="same person"):
        parse_pipeline_text(yaml.safe_dump({"name": "x", "steps": [
            {"parallel": [agent("a", assign="bob@x.io"), agent("b")]}]}), Path("p.yaml"))


def test_blocks_group_consecutive_steps_of_one_person_and_gates_alone_are_reviews():
    p = parse_pipeline_text(yaml.safe_dump({"name": "x", "steps": [
        agent("a"), agent("b", assign="Bob@x.io"), agent("c", assign="bob@x.io"),
        {"id": "g", "name": "G", "type": "gate", "assign": "ann@x.io"}, agent("d", assign="bob@x.io")]}), Path("p.yaml"))
    assert [[s.id for s in b] for b in blocks(p)] == [["b", "c"], ["g"], ["d"]]
    assert [[s.id for s in b] for b in handed_steps(p, "me@x.io")] == [["b", "c"], ["d"]]
    assert handed_steps(p, "bob@x.io") == []  # Bob's own steps run on his computer


def test_repo_id_is_the_same_for_every_clone_url(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-b", "main")
    for url in ("git@github.com:Org/Repo.git", "https://github.com/org/repo", "ssh://git@github.com:22/org/repo.git"):
        subprocess.run(["git", "-C", str(r), "remote", "remove", "origin"], capture_output=True)
        git(r, "remote", "add", "origin", url)
        assert shared.repo_id(r) == "github.com/org/repo"


# ---- alerts ----

def test_webhooks_are_checked_before_they_are_saved(store, tmp_path):
    with pytest.raises(ValueError, match="https"):
        alerts.save_hooks(store, tmp_path, [{"name": "team", "kind": "slack", "url": "ftp://x"}])
    with pytest.raises(ValueError, match="kind"):
        alerts.save_hooks(store, tmp_path, [{"name": "team", "kind": "teams", "url": "https://x"}])
    saved = alerts.save_hooks(store, tmp_path, [{"name": "team", "kind": "gchat", "url": "https://chat/x",
                                                 "events": ["gate", "nope"]}])
    assert saved == [{"name": "team", "kind": "gchat", "url": "https://chat/x", "events": ["gate"]}]
    assert alerts.body("gchat", "hi", {"run": 1}) == {"text": "hi"}
    assert alerts.body("generic", "hi", {"run": 1}) == {"text": "hi", "run": 1}


async def test_an_ask_goes_to_the_webhooks_that_want_it(store, tmp_path, monkeypatch):
    p = (tmp_path / "proj").resolve()
    (p / ".claude/pipelines").mkdir(parents=True)
    (p / PIPE).write_text(yaml.safe_dump({"name": "x", "steps": [{"id": "g", "name": "Review", "type": "gate"}]}))
    rid = store.create_run(p, PIPE, "Fix login", "s", None, 5.0)
    alerts.save_hooks(store, p, [{"name": "a", "kind": "slack", "url": "https://h/a", "events": ["gate"]},
                                 {"name": "b", "kind": "slack", "url": "https://h/b", "events": ["done"]}])
    sent = []

    async def fake_send(h, text, extra=None, timeout=10.0):
        sent.append((h["name"], text))
        return ""
    monkeypatch.setattr(alerts, "send", fake_send)
    bus = EventBus()
    alerts.attach(store, bus)
    bus.publish(Event(rid, 1, 0, "workbench", "ask", "g", {"ask_id": "x", "kind": "gate", "payload": {}}))
    bus.publish(Event(rid, 2, 0, "workbench", "text", "g", {"text": "hello"}))
    await until(lambda: sent)
    await asyncio.sleep(0.05)
    assert sent == [("a", f"proj · Run {rid} “Fix login”: Review is ready for your review.")]


# ---- report ----

async def test_report_uses_the_project_template_and_shows_check_evidence(tmp_path, monkeypatch):
    home = (tmp_path / "home").resolve()
    monkeypatch.setenv("WORKBENCH_HOME", str(home))
    p = (tmp_path / "proj").resolve()
    (p / ".claude/pipelines").mkdir(parents=True)
    (p / PIPE).write_text(yaml.safe_dump({"name": "x", "steps": [
        agent("a"), {"id": "c", "name": "Tests", "type": "check", "run": "echo all good"}]}))
    r = Runner(Store(home), {"claude-code": FakeProvider({})}, SlotLocks(), EventBus(), home / "cp.sqlite")
    try:
        rid = await r.start(p, PIPE, "Fix login", None)
        await until(lambda: r.store.get_run(rid).status == "done")
        md, used = report.render(r.store, r.snapshot(rid))
        assert used is None and "# Fix login" in md and "**Tests** passed: `echo all good`" in md and "all good" in md
        (p / ".claude/pipelines/report.md").write_text("Ticket note for {{ title }}: {{ a.output }} {{ unknown }}")
        md, used = report.render(r.store, r.snapshot(rid))
        assert used == ".claude/pipelines/report.md"
        assert md == "Ticket note for Fix login: done {{ unknown }}\n"
    finally:
        await r.close()


# ---- two teammates, one remote, one shared database ----

@pytest.fixture
def team(tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "POLL_S", 0.05)
    monkeypatch.setenv("WORKBENCH_HOME", str((tmp_path / "wb").resolve()))
    remote = (tmp_path / "remote.git").resolve()
    subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], check=True, capture_output=True)
    url = f"sqlite:///{tmp_path / 'shared.sqlite'}"

    def clone(name):
        d = (tmp_path / name).resolve()
        subprocess.run(["git", "clone", str(remote), str(d)], check=True, capture_output=True)
        git(d, "config", "user.email", f"{name}@x.io")
        git(d, "config", "user.name", name.title())
        return d

    alice = clone("alice")
    (alice / "README").write_text("hi\n")
    git(alice, "add", ".")
    git(alice, "commit", "-m", "init")
    git(alice, "push", "origin", "main")
    bob = clone("bob")

    def runner(name):
        home = (tmp_path / f"home-{name}").resolve()
        r = Runner(Store(home), {"claude-code": WritingFake({})}, SlotLocks(), EventBus(), home / "cp.sqlite")
        r.shared = Hub(r)
        return r

    ra, rb = runner("alice"), runner("bob")
    for r, d in ((ra, alice), (rb, bob)):
        r.store.add_project(d)
        shared.set_url(r.store, d, url)
    return alice, bob, ra, rb, url


def commit_pipeline(alice, *steps):
    (alice / ".claude/pipelines").mkdir(parents=True, exist_ok=True)
    (alice / PIPE).write_text(yaml.safe_dump({"name": "x", "steps": list(steps)}))
    git(alice, "add", ".")
    git(alice, "commit", "-m", "pipeline")
    git(alice, "push", "origin", "main")
    git(bob_of(alice), "pull", "origin", "main")
    git(alice, "checkout", "-b", "feat")


def bob_of(alice):
    return alice.parent / "bob"


async def test_a_handed_step_runs_on_the_teammates_computer_and_the_run_carries_on(team):
    alice, bob, ra, rb, url = team
    commit_pipeline(alice, agent("a"), agent("b", assign="bob@x.io"), agent("c"))
    try:
        rid = await ra.start(alice, PIPE, "Fix login", None)
        db = shared.db_for(url)
        box = await until(lambda: shared.inbox(db, shared.repo_id(bob), "bob@x.io"))
        req = box[0]
        assert req["kind"] == "handoff" and req["payload"]["steps"] == ["b"] and req["payload"]["branch"] == "feat"
        handed = await until(lambda: ra.snapshot(rid)["steps"][1]["shared"])
        assert handed["to_name"] == "bob@x.io"  # never seen in the database yet: named by email

        bob_run = await rb.shared.accept(bob, req["id"], 5.0)
        await until(lambda: rb.store.get_run(bob_run).status == "done")
        steps = {s["id"]: s for s in rb.snapshot(bob_run)["steps"]}
        assert steps["a"]["shared"] == {"kind": "handed", "from_name": "Alice"} and steps["c"]["status"] == "wait"

        await until(lambda: ra.store.get_run(rid).status == "done")
        assert (alice / "b.txt").read_text().startswith("b by run")  # Bob's work came back through the remote
        assert (alice / "c.txt").exists() and not (bob / "c.txt").exists()
        assert shared.get(db, req["id"])["status"] == "done"
        ev = [e.kind for e in ra.store.events(rid)]
        assert "handoff" in ev and "returned" in ev
        assert ra.snapshot(rid)["steps"][1]["shared"]["state"] == "done"
    finally:
        await ra.close()
        await rb.close()


async def test_a_declined_hand_off_fails_the_step_with_the_note(team):
    alice, bob, ra, rb, url = team
    commit_pipeline(alice, agent("a"), agent("b", assign="bob@x.io"))
    try:
        rid = await ra.start(alice, PIPE, "Fix login", None)
        db = shared.db_for(url)
        req = (await until(lambda: shared.inbox(db, shared.repo_id(bob), "bob@x.io")))[0]
        rb.shared.decline(bob, req["id"], "on leave")
        await until(lambda: ra.store.get_run(rid).status == "failed")
        err = next(e.data["message"] for e in ra.store.events(rid) if e.kind == "error")
        assert "declined B: on leave" in err
    finally:
        await ra.close()
        await rb.close()


async def test_a_review_assigned_to_a_teammate_is_answered_by_them(team):
    alice, bob, ra, rb, url = team
    commit_pipeline(alice, agent("a"), {"id": "g", "name": "Code review", "type": "gate", "assign": "bob@x.io",
                                        "on_send_back": "a"}, agent("c"))
    try:
        rid = await ra.start(alice, PIPE, "Fix login", None)
        req = (await until(lambda: rb.shared.inbox()))[0]
        assert req["kind"] == "review" and req["steps"] == ["Code review"] and "# Fix login" in req["report"]
        with pytest.raises(KeyError):  # only the person asked can answer
            ra.shared.decide(alice, req["id"], "approve", None)
        rb.shared.decide(bob, req["id"], "approve", "looks good")
        await until(lambda: ra.store.get_run(rid).status == "done")
        ans = next(e for e in ra.store.events(rid) if e.kind == "answer" and e.step_id == "g")
        assert ans.data["by"] == "Bob" and ans.data["note"] == "looks good"
        assert "Approved **Code review**, by Bob" in report.render(ra.store, ra.snapshot(rid))[0]
    finally:
        await ra.close()
        await rb.close()


async def test_without_a_shared_database_assigned_steps_run_here(team):
    alice, bob, ra, rb, url = team
    shared.set_url(ra.store, alice, "")
    commit_pipeline(alice, agent("a"), agent("b", assign="bob@x.io"))
    try:
        rid = await ra.start(alice, PIPE, "Fix login", None)
        await until(lambda: ra.store.get_run(rid).status == "done")
        assert (alice / "b.txt").exists()
    finally:
        await ra.close()
        await rb.close()


# ---- the API ----

def test_alerts_shared_and_report_endpoints(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from workbench.api import Services, create_app

    home = (tmp_path / "home").resolve()
    monkeypatch.setenv("WORKBENCH_HOME", str(home))
    proj = (tmp_path / "proj").resolve()
    proj.mkdir()
    git(proj, "init", "-b", "main")
    git(proj, "config", "user.email", "Ana@X.io")
    git(proj, "config", "user.name", "Ana")
    git(proj, "remote", "add", "origin", "git@github.com:org/shop.git")
    (proj / PIPE).parent.mkdir(parents=True)
    (proj / PIPE).write_text(yaml.safe_dump({"name": "x", "steps": [agent("a", assign="bob@x.io")]}))
    store = Store(home)
    app = create_app("tok", 4567, Services(store, Runner(store, {"claude-code": FakeProvider({})}, SlotLocks(), EventBus(),
                                                               home / "cp.sqlite")))
    with TestClient(app, base_url="http://127.0.0.1:4567", headers={"X-Workbench-Token": "tok"}) as c:
        key = c.post("/api/projects", json={"path": str(proj)}).json()["key"]
        hook = {"name": "team", "kind": "slack", "url": "https://hooks.example/x", "events": ["gate"]}
        assert c.put(f"/api/projects/{key}/alerts", json={"hooks": [hook]}).json()["hooks"] == [hook]
        assert c.put(f"/api/projects/{key}/alerts", json={"hooks": [{**hook, "url": "nope"}]}).status_code == 400

        s = c.get(f"/api/projects/{key}/shared").json()
        assert s["set"] is False and s["me"] == {"email": "ana@x.io", "name": "Ana"} and s["repo"] == "github.com/org/shop"
        assert c.put(f"/api/projects/{key}/shared", json={"url": "mysql://x"}).status_code == 400
        s = c.put(f"/api/projects/{key}/shared", json={"url": f"sqlite:///{tmp_path / 'team.sqlite'}"}).json()
        assert s["set"] and [m["email"] for m in s["members"]] == ["ana@x.io"]
        assert c.get("/api/shared/inbox").json() == {"requests": []}
        assert c.post("/api/shared/requests/nope/decide",
                      json={"project": key, "decision": "approve"}).status_code == 404

        # the editor sees assign, so saving keeps it
        steps = c.get(f"/api/projects/{key}/pipelines/file", params={"path": PIPE}).json()["pipeline"]["steps"]
        assert steps[0]["assign"] == "bob@x.io"
        shared.set_url(store, proj, "")  # no shared database: Bob's step runs here, and the report says whose it is
        rid = c.post(f"/api/projects/{key}/runs", json={"pipeline_file": PIPE, "title": "Fix login"}).json()["run_id"]
        for _ in range(300):
            if store.get_run(rid).status == "done":
                break
            import time
            time.sleep(0.02)
        md = c.get(f"/api/runs/{rid}/report").json()
        assert md["template"] is None and "| 01 | A (bob@x.io) | agent | done" in md["markdown"]
