import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from workbench import cli
from workbench.api import create_app
from workbench.pipeline import flat_steps, load_pipeline
from workbench.providers.demo import DEMO_SCRIPT

DEMO = Path(__file__).parent / "fixtures" / "demo-project"
PIPE = ".claude/pipelines/jira-to-mr.yaml"


def test_demo_script_covers_every_agent_step_of_the_fixture():
    steps = flat_steps(load_pipeline(DEMO / PIPE))
    assert {s.id for s in steps if s.type in ("agent", "action")} == set(DEMO_SCRIPT)
    assert [s.run for s in steps if s.type == "check"] == ["python -c \"print('ok')\""]


def test_demo_run_goes_through_asks_and_finishes(home, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "DEMO_DELAY", 0)
    project = tmp_path / "demo project"
    shutil.copytree(DEMO, project)
    app = create_app("t", 4567, cli.build_services(home, demo=True))
    with TestClient(app, base_url="http://127.0.0.1:4567", headers={"X-Workbench-Token": "t"}) as c:
        key = c.post("/api/projects", json={"path": str(project)}).json()["key"]
        rid = c.post(f"/api/projects/{key}/runs", json={"pipeline_file": PIPE, "title": "BRK-1482"}).json()["run_id"]
        asked = []
        for _ in range(1000):
            snap = c.get(f"/api/runs/{rid}").json()
            if snap["run"]["status"] in ("done", "failed", "stopped"):
                break
            for a in snap["pending"]:
                asked.append(a["kind"])
                c.post(f"/api/runs/{rid}/answer", json={
                    "ask_id": a["ask_id"], "decision": "allow_once" if a["kind"] in ("permission", "folder") else "approve"})
            time.sleep(0.02)
        assert snap["run"]["status"] == "done", snap["run"]
        assert asked.count("permission") == 1 and asked.count("folder") == 1 and asked.count("gate") == 3
        perm = next(e for e in app.state.services.store.events(rid) if e.kind == "ask" and e.data["kind"] == "permission")
        assert perm.step_id == "write-tests" and perm.data["payload"]["rule"] == "Bash(mvn *)"
        assert all(s["status"] == "done" for s in snap["steps"])  # incl. the real check step
        assert snap["run"]["cost_usd"] == pytest.approx(0.91)
