import asyncio
import os
import sys
import textwrap

import pytest

from workbench import machines as M
from workbench.pipeline import PipelineError

from test_context_session import pipeline, step
from test_runner import ask_of, fake, project, runner, tmp_home, until, write_pipeline  # noqa: F401 (fixtures)

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the stand-in machine needs a POSIX sh")


@pytest.fixture
def ssh(tmp_path, monkeypatch):
    """A stand-in for ssh: runs the remote command here, and its input ends when this process dies (as sshd's does)."""
    f = tmp_path / "fake_ssh.py"
    f.write_text(textwrap.dedent("""
        import os, shutil, subprocess, sys, threading
        if os.environ.get("FAKE_SSH_DOWN"):
            sys.stderr.write("ssh: connect to host box port 22: Connection refused\\n"); sys.exit(255)
        p = subprocess.Popen(["sh", "-c", sys.argv[-1]], stdin=subprocess.PIPE, start_new_session=True)
        def relay():
            try:
                shutil.copyfileobj(sys.stdin.buffer, p.stdin); p.stdin.close()
            except OSError: pass
        threading.Thread(target=relay, daemon=True).start()
        os._exit(p.wait())
    """), encoding="utf-8")
    monkeypatch.setenv("WORKBENCH_SSH", f"{sys.executable} {f}")
    return M.Machine("box", "me@box", str(tmp_path / "remote root"))


def project_files(repo):
    (repo / ".gitignore").write_text("build/\n.env\n")
    (repo / "src").mkdir()
    (repo / "src" / "a name.py").write_text("print(1)\n")
    (repo / "build").mkdir()
    (repo / "build" / "ignored.o").write_text("x")
    (repo / ".env").write_text("SECRET=1")
    (repo / "server.pem").write_text("k")
    (repo / ".env.example").write_text("SECRET=")
    return repo


def test_only_the_projects_own_files_are_sent_and_never_secrets(git_repo):
    send, left = M.files_to_send(project_files(git_repo))
    assert sorted(send) == [".env.example", ".gitignore", "a.txt", "src/a name.py"]
    assert left == ["server.pem"]  # .env is ignored by git, so it was never a candidate


def test_outside_git_dependency_folders_are_skipped(tmp_path):
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("x")
    (tmp_path / "main.c").write_text("int main(){}")
    (tmp_path / ".env").write_text("S=1")
    assert M.files_to_send(tmp_path) == (["main.c"], [".env"])


@pytest.mark.parametrize("host", ["-oProxyCommand=x", "a b", "me@box;rm -rf /", "", "$(x)"])
def test_a_host_that_ssh_or_a_shell_could_misread_is_refused(store, host):
    with pytest.raises(ValueError):
        M.save(store, "box", host, "work")


def test_machines_are_saved_and_removed(store):
    M.save(store, "box", "me@box", "")
    assert M.all_machines(store) == {"box": M.Machine("box", "me@box", M.DEFAULT_FOLDER)}
    M.remove(store, "box")
    assert M.all_machines(store) == {}


async def test_check_runs_there_with_the_files_and_follows_deletions(ssh, git_repo):
    project_files(git_repo)
    code, out, left = await M.run_check(ssh, git_repo, 'cat "src/a name.py"; pwd; test ! -e .env')
    assert code == 0 and "print(1)" in out and "remote root" in out and left == ["server.pem"]
    remote = next(__import__("pathlib").Path(ssh.folder).iterdir())
    (remote / "build").mkdir()
    (remote / "build" / "cache").write_text("keep")  # made over there by a build
    (git_repo / "src" / "a name.py").unlink()
    code, out, _ = await M.run_check(ssh, git_repo, 'test ! -e "src/a name.py" && cat build/cache && exit 3')
    assert (code, out.strip()) == (3, "keep")


async def test_an_unreachable_machine_says_so(ssh, git_repo, monkeypatch):
    monkeypatch.setenv("FAKE_SSH_DOWN", "1")
    with pytest.raises(M.MachineError, match="Connection refused"):
        await M.run_check(ssh, git_repo, "true")
    assert (await M.probe(ssh))["ok"] is False


async def test_probe_reports_the_machine(ssh):
    r = await M.probe(ssh)
    assert r["ok"] and r["system"] and r["folder"].endswith("remote root")


async def test_stop_ends_the_command_on_the_machine(ssh, git_repo, tmp_path):
    mark = tmp_path / "still-alive"
    t = asyncio.create_task(M.run_check(ssh, git_repo, f"(sleep 3; touch '{mark}') & sleep 30"))
    for _ in range(300):
        if list(__import__("pathlib").Path(ssh.folder).glob("*/a.txt")):
            break
        await asyncio.sleep(0.02)
    await asyncio.sleep(0.5)
    t.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t
    await asyncio.sleep(4)
    assert not mark.exists()


def test_only_checks_take_a_machine():
    assert pipeline({"id": "c", "name": "C", "type": "check", "run": "make", "machine": "box"}).steps[0].machine == "box"
    with pytest.raises(PipelineError, match="only check steps"):
        pipeline(step("a", machine="box"))
    with pytest.raises(PipelineError):
        pipeline({"id": "c", "name": "C", "type": "check", "run": "make", "machine": "bad name;"})


async def test_a_run_is_refused_for_a_machine_this_computer_lacks(runner, project):
    write_pipeline(project, {"id": "c", "name": "C", "type": "check", "run": "true", "machine": "nowhere"})
    from test_runner import PIPE
    with pytest.raises(ValueError, match="nowhere.*not set up"):
        await runner.start(project, PIPE, "t", None)


async def test_a_pipeline_check_runs_on_the_machine(runner, project, fake, ssh):
    from test_runner import PIPE
    M.save(runner.store, "box", ssh.host, ssh.folder)
    (project / "here.txt").write_text("from the project")
    write_pipeline(project, {"id": "c", "name": "C", "type": "check", "run": "cat here.txt; pwd", "machine": "box"},
                   {"id": "g", "name": "G", "type": "gate"})
    rid = await runner.start(project, PIPE, "t", None)
    await until(lambda: ask_of(runner, rid, "gate"))
    [entry] = [e for e in runner.store.transcript(rid, "c") if e["kind"] == "check"]
    assert entry["exit"] == 0 and entry["machine"] == "box"
    assert "from the project" in entry["output"] and "remote root" in entry["output"]
    assert runner.snapshot(rid)["steps"][0]["machine"] == "box"
