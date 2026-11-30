"""Run slots (D16): one active run per slot; other branches get a worktree under app home."""

import hashlib
import re
import subprocess
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from workbench.paths import app_home, project_key
from workbench.security import is_secret_path


@dataclass
class Slot:
    key: str
    cwd: Path
    branch: str | None
    worktree: bool


def _git(path: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {(r.stderr or r.stdout).strip()}")
    return r


def _dir_name(branch: str) -> str:
    # readable part plus a hash of the exact name: "a/b" vs "a__b", or "Feat" vs "feat" on Windows, never share a folder
    return re.sub(r"[^A-Za-z0-9._-]+", "_", branch)[:40] + "-" + hashlib.sha1(branch.encode()).hexdigest()[:8]


def _worktree_of(project: Path, branch: str) -> Path | None:
    """A workbench worktree that already has this branch (also one named by the older rule)."""
    root, path = (app_home() / "worktrees").resolve(), None
    for line in _git(project, "worktree", "list", "--porcelain", check=False).stdout.splitlines():
        if line.startswith("worktree "):
            path = Path(line[9:]).resolve()
        elif line == f"branch refs/heads/{branch}" and path and path.is_relative_to(root):
            return path
    return None


def _toplevel(project: Path) -> Path | None:
    r = _git(project, "rev-parse", "--show-toplevel", check=False)
    return Path(r.stdout.strip()).resolve() if r.returncode == 0 and r.stdout.strip() else None


def _check_branch(project: Path, branch: str) -> None:
    ok = bool(branch) and not branch.startswith("-") and (
        _git(project, "check-ref-format", "--branch", branch, check=False).returncode == 0
    )
    if not ok:
        raise ValueError(f"invalid branch name: {branch!r}")


def plan_slot(project: Path, branch: str | None) -> Slot:
    project = Path(project).resolve()
    top = _toplevel(project) if project.is_dir() else None
    if top is None:
        return Slot(f"dir:{project}", project, None, False)
    current = _git(project, "branch", "--show-current").stdout.strip()
    if branch is None:
        if not current:  # detached HEAD
            return Slot(f"dir:{project}", project, None, False)
        branch = current
    else:
        _check_branch(project, branch)
    key = f"git:{project_key(top)}:{branch}"
    if branch == current:
        return Slot(key, project, branch, False)
    cwd = _worktree_of(project, branch) or app_home() / "worktrees" / project_key(top) / _dir_name(branch)
    return Slot(key, cwd, branch, True)


def file_diff(slot: Slot, project: Path, path: str) -> str:
    """Unified diff of one file in a run's folder. A worktree run compares with where its branch left the
    project's branch, so the diff survives the run's own commit; a run in the project folder compares with
    HEAD. A new untracked file shows in full. Outside git: ""."""
    cwd = slot.cwd.resolve()
    f = (cwd / path).resolve()
    if not f.is_relative_to(cwd):
        raise ValueError("That file is outside the run's folder.")
    if is_secret_path(str(f)):
        raise ValueError("Workbench doesn't show secret files.")
    rel = f.relative_to(cwd).as_posix()
    base = "HEAD"
    if slot.worktree:
        mb = _git(cwd, "merge-base", "HEAD", _git(project, "rev-parse", "HEAD", check=False).stdout.strip(), check=False)
        base = mb.stdout.strip() if mb.returncode == 0 and mb.stdout.strip() else "HEAD"
    out = _git(cwd, "diff", "--no-color", base, "--", rel, check=False).stdout
    if not out and f.is_file() and _git(cwd, "ls-files", "--error-unmatch", "--", rel, check=False).returncode != 0:
        out = _git(cwd, "diff", "--no-color", "--no-index", "--", "/dev/null", rel, check=False).stdout
    return out


def ensure_slot(slot: Slot, project: Path) -> None:
    if not slot.worktree or (slot.cwd / ".git").exists():
        return
    slot.cwd.parent.mkdir(parents=True, exist_ok=True)
    exists = _git(project, "show-ref", "--verify", "--quiet", f"refs/heads/{slot.branch}", check=False)
    if exists.returncode == 0:
        _git(project, "worktree", "add", str(slot.cwd), slot.branch)
    else:
        _git(project, "worktree", "add", "-b", slot.branch, str(slot.cwd), "HEAD")


class SlotLocks:
    """In-process only; first acquirer holds, later ones queue FIFO."""

    def __init__(self) -> None:
        self._held: dict[str, int] = {}
        self._queue: dict[str, deque[int]] = {}

    def acquire(self, slot_key: str, run_id: int) -> int:
        if slot_key not in self._held:
            self._held[slot_key] = run_id
            return 0
        q = self._queue.setdefault(slot_key, deque())
        q.append(run_id)
        return len(q)

    def release(self, slot_key: str) -> int | None:
        q = self._queue.get(slot_key)
        if q:
            self._held[slot_key] = q.popleft()
            return self._held[slot_key]
        self._held.pop(slot_key, None)
        return None

    def remove(self, slot_key: str, run_id: int) -> None:
        """Drop a queued run (stopped before its turn)."""
        q = self._queue.get(slot_key)
        if q and run_id in q:
            q.remove(run_id)

    def position(self, run_id: int) -> int:
        """0 if holding (or unknown), else 1-based queue position."""
        for q in self._queue.values():
            if run_id in q:
                return list(q).index(run_id) + 1
        return 0
