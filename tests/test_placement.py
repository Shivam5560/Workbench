import subprocess

import pytest

from workbench import placement
from workbench.providers.base import StepResult
from workbench.providers.fake import FakeProvider


def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True).stdout.strip()


def says(text, ok=True, error=None):
    return FakeProvider({placement.STEP: [StepResult(ok, "s", 0.002, 10, text, error)]})


async def test_the_agent_decides_from_an_empty_folder(git_repo):
    fake = says('Sure.\n```json\n{"mode": "worktree", "branch": "feat/search", "reason": "long job"}\n```')
    (git_repo / "a.txt").write_text("edited")
    got = await placement.decide(fake, "claude-code", git_repo, "build search while I keep working")
    assert got == {"mode": "worktree", "branch": "feat/search", "reason": "long job", "question": None,
                   "options": [], "current": "main", "dirty": ["a.txt"], "cost_usd": 0.002}
    req = fake.requests[0]
    assert req.cwd != git_repo and req.context == "lean" and req.model == "haiku" and not req.folders
    assert "build search while I keep working" in req.prompt and "main" in req.prompt and "a.txt" in req.prompt


async def test_the_agent_may_ask_instead(git_repo):
    got = await placement.decide(says('{"question": "Keep your edits?", "options": ["yes", "no"]}'), "codex",
                                 git_repo, "do it")
    assert (got["mode"], got["question"], got["options"]) == (None, "Keep your edits?", ["yes", "no"])


@pytest.mark.parametrize("answer", ["no json here", '{"mode": "elsewhere", "branch": "x"}',
                                    '{"mode": "branch", "branch": "-f"}', '{"mode": "branch", "branch": "a b"}',
                                    '{"mode": "worktree", "branch": "main"}'])
async def test_an_unusable_answer_is_refused(git_repo, answer):
    with pytest.raises(ValueError):
        await placement.decide(says(answer), "claude-code", git_repo, "q")


async def test_a_failed_agent_says_why(git_repo):
    with pytest.raises(ValueError, match="not signed in"):
        await placement.decide(says("", False, "not signed in"), "codex", git_repo, "q")


def dirty(repo):
    (repo / "a.txt").write_text("edited")
    (repo / "new.txt").write_text("new")


def test_switch_asks_what_to_do_with_uncommitted_changes(git_repo):
    dirty(git_repo)
    with pytest.raises(ValueError, match="2 uncommitted"):
        placement.switch_here(git_repo, "feat/x", "ask")
    assert git(git_repo, "branch", "--show-current") == "main"


@pytest.mark.parametrize("how", ["bring", "stash", "commit"])
def test_switch_does_what_was_chosen_with_the_changes(git_repo, how):
    dirty(git_repo)
    placement.switch_here(git_repo, "feat/x", how)
    assert git(git_repo, "branch", "--show-current") == "feat/x"
    status = git(git_repo, "status", "--porcelain")
    if how == "bring":
        assert "a.txt" in status and "new.txt" in status
    else:
        assert status == ""
    assert (git(git_repo, "stash", "list") != "") == (how == "stash")
    assert (git(git_repo, "log", "-1", "--format=%s") == "WIP before feat/x") == (how == "commit")


def test_switch_with_nothing_to_keep_needs_no_choice(git_repo):
    placement.switch_here(git_repo, "feat/x", "ask")
    placement.switch_here(git_repo, "main", "ask")  # an existing branch
    assert git(git_repo, "branch", "--show-current") == "main"


def test_commit_never_takes_a_secret_file(git_repo):
    (git_repo / ".env").write_text("K=1")
    with pytest.raises(ValueError, match=r"\.env"):
        placement.switch_here(git_repo, "feat/x", "commit")
    assert git(git_repo, "status", "--porcelain") == "?? .env"


def test_a_switch_that_fails_gives_the_stashed_changes_back(git_repo, tmp_path):
    git(git_repo, "worktree", "add", "-b", "busy", str(tmp_path / "other"))
    dirty(git_repo)
    with pytest.raises(ValueError):
        placement.switch_here(git_repo, "busy", "stash")
    assert (git_repo / "new.txt").exists() and git(git_repo, "stash", "list") == ""
