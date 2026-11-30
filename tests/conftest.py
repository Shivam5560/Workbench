import pytest
from fastapi.testclient import TestClient

from workbench.api import create_app


@pytest.fixture
def client_factory():
    def make(token="t", port=4567, **kw):
        return TestClient(create_app(token, port, **kw))

    return make


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path.resolve() / "wb-home"
    monkeypatch.setenv("WORKBENCH_HOME", str(h))
    return h


@pytest.fixture
def git_repo(tmp_path):
    import subprocess

    repo = (tmp_path / "my repo").resolve()
    repo.mkdir()

    def git(*a):
        subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True)

    git("init", "-b", "main")
    git("config", "user.name", "t")
    git("config", "user.email", "t@example.com")
    (repo / "a.txt").write_text("a")
    git("add", ".")
    git("commit", "-m", "init")
    return repo
