import pytest
import yaml
from fastapi.testclient import TestClient

from workbench.api import Services, create_app
from workbench.bus import EventBus
from workbench.engine.runner import Runner
from workbench.providers.codex import CodexProvider
from workbench.providers.copilot import CopilotProvider
from workbench.providers.fake import FakeProvider
from workbench.slots import SlotLocks
from workbench.store import Store

TOKEN = "tok"


@pytest.fixture
def tree(tmp_path):
    proj = (tmp_path / "broker").resolve()
    proj.mkdir()
    (tmp_path / "broker-frontend").mkdir()
    (tmp_path / "contracts").mkdir()
    (proj / "CLAUDE.md").write_text("The frontend lives in ../broker-frontend\n", encoding="utf-8")
    return proj


@pytest.fixture
def api(home, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)  # neither CLI is installed here
    store = Store(home)
    providers = {"claude-code": FakeProvider({}), "codex": CodexProvider(), "github-copilot": CopilotProvider()}
    app = create_app(TOKEN, 4567, Services(store, Runner(store, providers, SlotLocks(), EventBus(), home / "checkpoints.sqlite")))
    with TestClient(app, base_url="http://127.0.0.1:4567", headers={"X-Workbench-Token": TOKEN}) as c:
        yield c


def open_(api, path):
    return api.post("/api/projects", json={"path": str(path)}).json()["key"]


def test_settings_default_agent_and_suggested_folder(api, tree):
    key = open_(api, tree)
    r = api.get(f"/api/projects/{key}/settings").json()
    assert r["agent"] == "claude-code"
    assert r["linked"] == [{"path": str((tree.parent / "broker-frontend").resolve()), "shown": "../broker-frontend",
                            "name": "broker-frontend", "access": "ask", "source": "From CLAUDE.md, line 1",
                            "quote": "The frontend lives in ../broker-frontend"}]


def test_set_agent_shows_on_home(api, tree):
    key = open_(api, tree)
    assert api.put(f"/api/projects/{key}/agent", json={"agent": "codex"}).json() == {"agent": "codex"}
    assert api.get(f"/api/projects/{key}/settings").json()["agent"] == "codex"
    assert api.get("/api/home").json()["lines"][0]["agent"] == "codex"
    assert api.put(f"/api/projects/{key}/agent", json={"agent": "gpt"}).status_code == 422


def test_link_folder_by_hand_and_change_access(api, tree):
    key = open_(api, tree)
    r = api.put(f"/api/projects/{key}/linked", json={"path": "../contracts", "access": "read"})
    assert r.status_code == 200 and (r.json()["shown"], r.json()["source"]) == ("../contracts", "Added by you")
    api.put(f"/api/projects/{key}/linked", json={"path": "../broker-frontend", "access": "never"})
    got = [(f["shown"], f["access"], f["source"]) for f in api.get(f"/api/projects/{key}/settings").json()["linked"]]
    assert got == [("../contracts", "read", "Added by you"), ("../broker-frontend", "never", "From CLAUDE.md, line 1")]


@pytest.mark.parametrize("path,msg", [
    ("../nope", "Folder not found: ../nope"),
    (".", "That folder is inside this project, so its agents can already reach it.")])
def test_link_folder_refusals(api, tree, path, msg):
    key = open_(api, tree)
    r = api.put(f"/api/projects/{key}/linked", json={"path": path, "access": "read"})
    assert (r.status_code, r.json()["error"]) == (400, msg)
    assert api.put(f"/api/projects/{key}/linked", json={"path": "../contracts", "access": "sometimes"}).status_code == 422


def test_agents_report_missing_cli_and_start_is_refused(api, tree):
    agents = {a["name"]: a for a in api.get("/api/agents").json()}
    assert agents["codex"] == {"name": "codex", "label": "Codex", "available": False,
                               "reason": "codex was not found on PATH"}
    assert agents["github-copilot"]["available"] is False
    (tree / ".codex/pipelines").mkdir(parents=True)
    (tree / ".codex/pipelines/p.yaml").write_text(yaml.safe_dump(
        {"name": "P", "agent": "codex", "steps": [{"id": "a", "name": "A", "type": "agent", "prompt": "x"}]}),
        encoding="utf-8")
    key = open_(api, tree)
    r = api.post(f"/api/projects/{key}/runs", json={"pipeline_file": ".codex/pipelines/p.yaml", "title": "t"})
    assert (r.status_code, r.json()["error"]) == (400, "Codex not found: codex was not found on PATH")



def test_saved_folder_that_is_gone_can_still_be_changed(api, tree):
    """M7: a linked folder deleted from disk can still be set to Never."""
    key = open_(api, tree)
    gone = tree.parent / "contracts"
    assert api.put(f"/api/projects/{key}/linked", json={"path": "../contracts", "access": "read"}).status_code == 200
    gone.rmdir()
    r = api.put(f"/api/projects/{key}/linked", json={"path": str(gone.resolve()), "access": "never"})
    assert (r.status_code, r.json()["access"]) == (200, "never")
    assert api.put(f"/api/projects/{key}/linked", json={"path": "../contracts", "access": "never"}).status_code == 200


def test_agent_models_come_from_the_agent_or_say_why_not(api):
    assert api.get("/api/agents/nope/models").status_code == 404
    r = api.get("/api/agents/codex/models").json()
    assert r == {"models": [], "error": "codex was not found on PATH"}
    prov = api.app.state.services.runner.providers["claude-code"]
    asked = []

    async def models():
        asked.append(1)
        return [{"id": "m", "name": "M", "description": "", "efforts": [], "default": False}]

    prov.models = models
    for _ in range(2):  # the second answer comes from the cache
        assert api.get("/api/agents/claude-code/models").json()["models"][0]["id"] == "m"
    assert asked == [1]
