import os
import stat
import hashlib
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from workbench.api import Services, create_app
from workbench.bus import EventBus
from workbench.engine.runner import Runner
from workbench.pipeline import PipelineError, load_pipeline, slugify_filename
from workbench.providers.fake import FakeProvider
from workbench.slots import SlotLocks
from workbench.store import Store

FX = Path(__file__).parent / "fixtures"
TOKEN = "tok"
REL = ".claude/pipelines/jira-to-mr.yaml"
NEW = "name: Review only\nagent: codex\nsteps:\n  - id: a\n    name: A\n    type: agent\n    prompt: do a\n"


class NotReady(FakeProvider):
    def available(self):
        return False, "not set up yet"


@pytest.fixture
def api(home):
    store = Store(home)
    providers = {"claude-code": FakeProvider({}), "codex": NotReady({}, name="codex")}
    svc = Services(store, Runner(store, providers, SlotLocks(), EventBus(), home / "checkpoints.sqlite"))
    with TestClient(create_app(4567, svc), base_url="http://127.0.0.1:4567",
                    headers={"X-Workbench-Token": TOKEN}) as c:
        yield c


@pytest.fixture
def project(tmp_path):
    p = (tmp_path / "proj").resolve()
    (p / ".claude/pipelines").mkdir(parents=True)
    shutil.copy(FX / "jira-to-mr.yaml", p / REL)
    return p


def open_(api, path):
    return api.post("/api/projects", json={"path": str(path)}).json()["key"]


def get(api, key, rel=REL):
    return api.get(f"/api/projects/{key}/pipelines/file", params={"path": rel})


def put(api, key, **body):
    return api.put(f"/api/projects/{key}/pipelines", json=body)


def test_editor_golden_loads_to_same_pipeline():
    assert load_pipeline(FX / "jira-to-mr.editor.yaml") == load_pipeline(FX / "jira-to-mr.yaml")


def test_slugify_filename():
    assert slugify_filename("Jira to MR!") == "jira-to-mr.yaml"
    assert slugify_filename("???") == "pipeline.yaml"


def test_load_pipeline_error_has_line(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("name: x\nsteps:\n  - id: c\n    name: C\n    type: check\n")
    with pytest.raises(PipelineError) as e:
        load_pipeline(f)
    assert e.value.line == 3


def test_get_pipeline_file_returns_model_and_etag(api, project):
    key = open_(api, project)
    r = get(api, key).json()
    assert r["pipeline"] == json.loads((FX / "jira-to-mr.json").read_text())
    assert len(r["etag"]) == 64 and r["file"] == REL
    assert r["etag"] == hashlib.sha256((project / REL).read_bytes()).hexdigest()
    assert r["yaml"] == (project / REL).read_text()  # read_text normalises CRLF checkouts


def test_get_missing_is_404_and_invalid_is_422_with_yaml(api, project):
    key = open_(api, project)
    assert get(api, key, ".claude/pipelines/nope.yaml").status_code == 404
    (project / ".claude/pipelines/bad.yaml").write_text("name: x\nsteps:\n  - id: c\n    name: C\n    type: check\n")
    r = get(api, key, ".claude/pipelines/bad.yaml")
    assert r.status_code == 422
    assert r.json()["line"] == 3 and "run" in r.json()["error"] and r.json()["yaml"].startswith("name: x")


def test_save_existing_writes_verbatim(api, project):
    key = open_(api, project)
    g = get(api, key).json()
    golden = (FX / "jira-to-mr.editor.yaml").read_bytes()
    r = put(api, key, file=g["file"], yaml=golden.decode(), etag=g["etag"])
    assert r.status_code == 200 and r.json()["file"] == REL
    assert (project / REL).read_bytes() == golden
    assert r.json()["etag"] == hashlib.sha256(golden).hexdigest()


def test_save_normalises_crlf(api, project):
    key = open_(api, project)
    g = get(api, key).json()
    put(api, key, file=g["file"], yaml=g["yaml"].replace("\n", "\r\n"), etag=g["etag"])
    assert b"\r" not in (project / REL).read_bytes()


def test_save_conflict_when_changed_on_disk(api, project):
    key = open_(api, project)
    g = get(api, key).json()
    (project / REL).write_text(g["yaml"] + "\n# edited\n")
    r = put(api, key, file=g["file"], yaml=g["yaml"], etag=g["etag"])
    assert r.status_code == 409 and r.json()["error"] == "This file changed on disk since you opened it."


def test_save_existing_must_match_agent_folder(api, project):
    key = open_(api, project)
    g = get(api, key).json()
    r = put(api, key, file=g["file"], yaml=NEW, etag=g["etag"])
    assert r.status_code == 422 and r.json()["error"] == "agent does not match the folder"


def test_save_new_creates_folder_and_refuses_overwrite(api, tmp_path):
    p = tmp_path / "bare"
    p.mkdir()
    key = open_(api, p)
    r = put(api, key, file=None, yaml=NEW, etag=None)
    assert r.status_code == 200 and r.json()["file"] == ".codex/pipelines/review-only.yaml"
    assert (p / ".codex/pipelines/review-only.yaml").read_text() == NEW
    r = put(api, key, file=None, yaml=NEW, etag=None)
    assert r.status_code == 409 and r.json()["error"] == "A pipeline named review-only.yaml already exists."


def test_save_invalid_yaml_is_422_with_line(api, project):
    key = open_(api, project)
    g = get(api, key).json()
    bad = "name: x\nsteps:\n  - id: c\n    name: C\n    type: check\n"
    r = put(api, key, file=g["file"], yaml=bad, etag=g["etag"])
    assert r.status_code == 422 and r.json()["line"] == 3 and "run" in r.json()["error"]
    assert (project / REL).read_text() == g["yaml"]


@pytest.mark.parametrize("bad", ["../x.yaml", ".claude/workflows/a.yaml", "src/a.yaml", ".claude/pipelines/a.txt",
                                 "C:/Windows/a.yaml", ".claude/pipelines/missing.yaml"])
def test_save_rejects_paths_outside_pipeline_dirs(api, project, bad):
    (project / ".claude/workflows").mkdir()
    (project / ".claude/workflows/a.yaml").write_text("x")
    (project / ".claude/pipelines/a.txt").write_text("x")
    key = open_(api, project)
    before = sorted(str(f) for f in project.parent.rglob("*") if f.is_file())
    r = put(api, key, file=bad, yaml=(FX / "jira-to-mr.yaml").read_text(), etag="0" * 64)
    assert r.status_code == 400
    assert before == sorted(str(f) for f in project.parent.rglob("*") if f.is_file())


def test_agents_lists_three_with_availability(api):
    r = api.get("/api/agents").json()
    assert [a["name"] for a in r] == ["claude-code", "codex", "github-copilot"]
    assert [a["label"] for a in r] == ["Claude Code", "Codex", "GitHub Copilot"]
    assert [a["available"] for a in r] == [True, False, False]
    assert r[1]["reason"] == "not set up yet" and r[2]["reason"] == "not set up yet"


def test_get_non_utf8_is_422_without_yaml(api, project):
    (project / ".claude/pipelines/latin.yaml").write_bytes(b"name: caf\xe9\nsteps: []\n")
    key = open_(api, project)
    r = get(api, key, ".claude/pipelines/latin.yaml")
    assert r.status_code == 422
    body = r.json()
    assert body["line"] is None and body["yaml"] is None and body["error"].startswith("cannot read file:")


def test_save_leaves_no_temp_files(api, project):
    key = open_(api, project)
    g = get(api, key).json()
    put(api, key, file=g["file"], yaml=g["yaml"] + "# x\n", etag=g["etag"])
    put(api, key, file=None, yaml=NEW.replace("agent: codex", "agent: claude-code"), etag=None)
    assert sorted(f.name for f in (project / ".claude/pipelines").iterdir()) == ["jira-to-mr.yaml", "review-only.yaml"]


@pytest.mark.parametrize("dangling", [False, True])
def test_save_new_refuses_symlinked_pipelines_dir(api, tmp_path, dangling):
    p = tmp_path / "proj"
    (p / ".claude").mkdir(parents=True)
    outside = tmp_path / "outside"
    if not dangling:
        outside.mkdir()
    try:
        (p / ".claude/pipelines").symlink_to(outside, target_is_directory=True)
    except OSError:
        try:  # Windows without symlink rights: a junction redirects the folder the same way
            import _winapi
            _winapi.CreateJunction(str(outside), str(p / ".claude/pipelines"))
        except (ImportError, OSError):
            pytest.skip("cannot create symlinks here")
    key = open_(api, p)
    r = put(api, key, file=None, yaml=NEW.replace("agent: codex", "agent: claude-code"), etag=None)
    assert r.status_code == 400
    assert not outside.exists() or not any(outside.iterdir())


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_save_keeps_file_mode(api, project):
    key = open_(api, project)
    f = project / REL
    f.chmod(0o664)
    g = get(api, key).json()
    assert put(api, key, file=g["file"], yaml=g["yaml"], etag=g["etag"]).status_code == 200
    assert stat.S_IMODE(f.stat().st_mode) == 0o664



def test_step_json_carries_model(api, project):
    key = open_(api, project)
    (project / ".claude/pipelines/m.yaml").write_text(
        "name: M\nsteps:\n  - id: a\n    name: A\n    type: agent\n    model: sonnet\n    prompt: p\n")
    assert get(api, key, ".claude/pipelines/m.yaml").json()["pipeline"]["steps"][0]["model"] == "sonnet"


def test_add_the_sdlc_pipeline(api, project, tmp_path, monkeypatch):
    mine = tmp_path / "me"
    mine.mkdir()
    (mine / "settings.json").write_text(json.dumps({"enabledPlugins": {
        "superpowers@claude-plugins-official": True, "ponytail@ponytail": False, "other@x": True}}))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(mine))
    (project / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Bash(rm:*)"]}}))
    key = open_(api, project)
    r = api.post(f"/api/projects/{key}/pipelines/sdlc")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["file"] == ".claude/pipelines/sdlc.yaml" and body["plugins"] == ["superpowers@claude-plugins-official"]
    assert "ponytail@ponytail" in body["missing"]
    assert (project / ".claude/pipelines/sdlc/build.md").is_file()
    settings = json.loads((project / ".claude/settings.json").read_text())
    assert settings == {"permissions": {"deny": ["Bash(rm:*)"]},
                        "enabledPlugins": {"superpowers@claude-plugins-official": True}}
    pipes = api.get(f"/api/projects/{key}/pipelines").json()
    assert not pipes["errors"] and {p["name"] for p in pipes["pipelines"]} >= {"SDLC: requirement to PR"}
    assert api.post(f"/api/projects/{key}/pipelines/sdlc").status_code == 409


def test_the_sdlc_pipeline_leaves_an_existing_default(api, project, tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "none"))
    key = open_(api, project)
    api.post(f"/api/projects/{key}/pipelines/sdlc")
    default = {p["name"]: p["default"] for p in api.get(f"/api/projects/{key}/pipelines").json()["pipelines"]}
    assert default["SDLC: requirement to PR"] is False  # the project's jira-to-mr stays the default


def test_add_sdlc_refuses_a_pipelines_folder_outside_the_project(api, project, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    shutil.rmtree(project / ".claude/pipelines")
    (project / ".claude/pipelines").symlink_to(outside, target_is_directory=True)
    key = open_(api, project)
    assert api.post(f"/api/projects/{key}/pipelines/sdlc").status_code == 400
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("mine, project_settings", [({"enabledPlugins": ["x"]}, {}),
                                                    ({"enabledPlugins": {"ponytail@ponytail": True}}, {"enabledPlugins": None})])
def test_add_sdlc_with_odd_settings_still_adds_it(api, project, tmp_path, monkeypatch, mine, project_settings):
    (tmp_path / "me").mkdir()
    (tmp_path / "me" / "settings.json").write_text(json.dumps(mine))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "me"))
    (project / ".claude/settings.json").write_text(json.dumps(project_settings))
    key = open_(api, project)
    r = api.post(f"/api/projects/{key}/pipelines/sdlc")
    assert r.status_code == 200 and r.json()["plugins"] == []
    assert json.loads((project / ".claude/settings.json").read_text()) == project_settings  # left as it was
