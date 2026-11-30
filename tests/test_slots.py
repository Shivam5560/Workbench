import subprocess

import pytest

from workbench.slots import SlotLocks, ensure_slot, file_diff, plan_slot


def _branch(cwd):
    return subprocess.run(
        ["git", "-C", str(cwd), "branch", "--show-current"], capture_output=True, text=True
    ).stdout.strip()


def test_no_git_slot_is_folder(tmp_path):
    p = (tmp_path / "my proj").resolve()
    s = plan_slot(tmp_path / "my proj", None)
    assert s.key == f"dir:{p}" and s.cwd == p and not s.worktree and s.branch is None


def test_current_branch_uses_project_folder(git_repo):
    s = plan_slot(git_repo, None)
    assert s.branch == "main" and s.cwd == git_repo and s.key.endswith(":main") and not s.worktree
    assert plan_slot(git_repo, "main") == s


def test_other_branch_gets_worktree(git_repo, home):
    s = plan_slot(git_repo, "feature/BRK-1482-fee-cap")
    ensure_slot(s, git_repo)
    assert s.worktree and s.cwd.parent.parent == home / "worktrees"
    assert _branch(s.cwd) == "feature/BRK-1482-fee-cap"
    assert s.key.endswith(":feature/BRK-1482-fee-cap")


def test_existing_branch_worktree(git_repo, home):
    subprocess.run(["git", "-C", str(git_repo), "branch", "exists"], check=True)
    s = plan_slot(git_repo, "exists")
    ensure_slot(s, git_repo)
    assert _branch(s.cwd) == "exists"


def test_ensure_slot_is_idempotent(git_repo, home):
    s = plan_slot(git_repo, "feature/x")
    ensure_slot(s, git_repo)
    ensure_slot(s, git_repo)
    assert _branch(s.cwd) == "feature/x"


def test_detached_head_falls_back_to_folder(git_repo):
    subprocess.run(["git", "-C", str(git_repo), "checkout", "--detach"], check=True, capture_output=True)
    s = plan_slot(git_repo, None)
    assert s.key == f"dir:{git_repo}" and s.branch is None and not s.worktree


@pytest.mark.parametrize("bad", ["a b", "-x", "a..b", "x.lock", "a~1", ""])
def test_bad_branch_name_rejected(git_repo, bad):
    with pytest.raises(ValueError):
        plan_slot(git_repo, bad)


def test_same_slot_queues():
    l = SlotLocks()
    assert l.acquire("k", 1) == 0
    assert l.acquire("k", 2) == 1
    assert l.acquire("k", 3) == 2
    assert l.acquire("other", 9) == 0
    assert l.position(3) == 2 and l.position(1) == 0
    assert l.release("k") == 2
    assert l.position(3) == 1
    assert l.release("k") == 3
    assert l.release("k") is None
    assert l.acquire("k", 4) == 0


def test_worktree_names_never_collide(git_repo, home):
    a, b = plan_slot(git_repo, "a/b"), plan_slot(git_repo, "a__b")
    assert a.cwd != b.cwd and a.cwd.parent == b.cwd.parent
    assert plan_slot(git_repo, "Feat").cwd.name.lower() != plan_slot(git_repo, "feat").cwd.name.lower()


def test_existing_workbench_worktree_is_reused(git_repo, home):
    old = home / "worktrees" / "old-name"
    subprocess.run(["git", "-C", str(git_repo), "worktree", "add", "-b", "x/y", str(old), "HEAD"],
                   check=True, capture_output=True)
    assert plan_slot(git_repo, "x/y").cwd == old.resolve()


def test_failed_worktree_add_reports_git_stderr(git_repo, home):
    s = plan_slot(git_repo, "feature/x")
    s.cwd.mkdir(parents=True)
    (s.cwd / "junk").write_text("x")  # a non-empty target: git refuses
    with pytest.raises(RuntimeError, match="already exists"):
        ensure_slot(s, git_repo)


def test_file_diff_survives_the_runs_commit_and_shows_new_files(git_repo, home):
    s = plan_slot(git_repo, "feature/x")
    ensure_slot(s, git_repo)
    (s.cwd / "a.txt").write_text("b")
    subprocess.run(["git", "-C", str(s.cwd), "commit", "-qam", "change"], check=True)
    (s.cwd / "new.txt").write_text("fresh\n")
    assert "-a" in file_diff(s, git_repo, "a.txt") and "+b" in file_diff(s, git_repo, "a.txt")
    assert "+fresh" in file_diff(s, git_repo, str(s.cwd / "new.txt"))  # absolute paths from the transcript work too
    assert file_diff(plan_slot(git_repo, None), git_repo, "a.txt") == ""  # the project folder itself is untouched
    for bad in ("../outside.txt", ".env"):
        with pytest.raises(ValueError):
            file_diff(s, git_repo, bad)
