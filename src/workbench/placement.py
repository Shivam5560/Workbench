"""Where a run works, decided from a description: a new branch in the project folder, or a separate worktree."""
from __future__ import annotations

import asyncio
import itertools
import json
import tempfile
from pathlib import Path

from workbench.pipeline import AgentName
from workbench.providers.base import Provider, QuestionAsk, StepRequest
from workbench.security import is_secret_path
from workbench.slots import _check_branch, _git, _toplevel

STEP = "placement"
TIMEOUT_S = 120
_ids = itertools.count(1)

PROMPT = """Decide where a piece of work should run in a git project. Use no tools: answer from what is below.

- "branch": a new branch checked out in the project folder itself. Local files that git ignores (virtualenv,
  node_modules, indexes, build output) are there, but the person's own checkout moves to the branch.
- "worktree": a separate folder for the branch. The person's checkout stays as it is, so they can keep working, but
  only files tracked by git are there.

Current branch: {current}
Other branches: {branches}
Uncommitted files: {dirty}

The work, in the person's words:
<work>
{query}
</work>

Reply with one JSON object and nothing else. Either
{{"mode": "branch" or "worktree", "branch": "<short git branch name, an existing one if they mean it>", "reason": "<one sentence>"}}
or, if their words give you nothing to choose by (what the work is, or whether they want to keep using their
checkout meanwhile), do not guess: ask,
{{"question": "<one short question>", "options": ["<answer>", "<answer>"]}}"""


def _top(project: Path) -> Path:
    top = _toplevel(project)
    if top is None:
        raise ValueError("This project is not a git repository, so there is no branch or worktree to choose.")
    return top


def _dirty(project: Path) -> list[str]:
    out = _git(project, "status", "--porcelain", "--untracked-files=all").stdout.splitlines()
    return [line[3:].split(" -> ")[-1].strip('"') for line in out]


def state(project: Path) -> tuple[str, list[str], list[str]]:
    """(current branch, "" when detached; other branches, newest first; uncommitted files)."""
    _top(project)
    current = _git(project, "branch", "--show-current").stdout.strip()
    names = _git(project, "for-each-ref", "--sort=-committerdate", "--format=%(refname:short)", "refs/heads").stdout
    return current, [b for b in names.split() if b != current], _dirty(project)


def _answer(project: Path, text: str, current: str) -> dict:
    try:
        got = json.loads(text[text.index("{"):text.rindex("}") + 1])
        question = str(got.get("question") or "").strip()
        if question:
            return {"mode": None, "branch": None, "reason": None, "question": question,
                    "options": [str(o) for o in got.get("options") or []][:4]}
        mode, branch = got["mode"], str(got["branch"]).strip()
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise ValueError("The agent's answer couldn't be read. Try again, or choose yourself.") from e
    if mode not in ("branch", "worktree"):
        raise ValueError(f"The agent answered {mode!r}, which is neither a branch nor a worktree.")
    _check_branch(project, branch)
    if mode == "worktree" and branch == current:
        raise ValueError(f"The agent asked for a worktree of {branch}, which is already checked out here.")
    return {"mode": mode, "branch": branch, "reason": str(got.get("reason") or ""), "question": None, "options": []}


async def decide(provider: Provider, agent: AgentName, project: Path, query: str) -> dict:
    current, others, dirty = await asyncio.to_thread(state, project)
    prompt = PROMPT.format(current=current or "(detached)", branches=", ".join(others[:30]) or "none",
                           dirty=", ".join(dirty[:30]) or "none", query=query.strip())

    async def ignore(event) -> None:
        pass

    async def refuse(ask):
        return None if isinstance(ask, QuestionAsk) else "deny"

    run_id = -next(_ids)  # no run: a negative id of its own, so two decisions never share a client
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as empty:  # the decider can't touch the project
        req = StepRequest(run_id, STEP, prompt, Path(empty), [], None, 0.5,
                          model="haiku" if agent == "claude-code" else None, context="lean")
        try:
            res = await asyncio.wait_for(provider.run_step(req, ignore, refuse), TIMEOUT_S)
        except asyncio.TimeoutError:
            await provider.cancel(run_id, STEP)
            raise ValueError("The agent took too long to decide. Try again, or choose yourself.") from None
    if not res.ok:
        raise ValueError(f"The agent couldn't decide: {res.error or 'no message'}")
    return {**_answer(project, res.summary, current), "current": current, "dirty": dirty, "cost_usd": res.cost_usd}


def switch_here(project: Path, branch: str, changes: str) -> None:
    """Puts the project folder on `branch`, making it from here if new. changes: what to do with uncommitted
    files: "bring" them along, "stash" them, "commit" them here first, or "ask" (refused while there are any)."""
    _top(project)
    _check_branch(project, branch)
    if _git(project, "branch", "--show-current").stdout.strip() == branch:
        return
    dirty = _dirty(project)
    if dirty and changes == "ask":
        raise ValueError(f"There are {len(dirty)} uncommitted files here. Choose what to do with them: bring them "
                         "to the new branch, stash them, or commit them first.")
    stashed = False
    try:
        if dirty and changes == "commit":
            secret = [f for f in dirty if is_secret_path(f)]
            if secret:
                raise ValueError(f"Workbench won't commit secret files: {', '.join(secret[:5])}. "
                                 "Bring the changes along, or stash them.")
            _git(project, "add", "-A")
            _git(project, "commit", "-m", f"WIP before {branch}")
        elif dirty and changes == "stash":
            _git(project, "stash", "push", "--include-untracked", "-m", f"workbench: before {branch}")
            stashed = True
        exists = _git(project, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False).returncode == 0
        _git(project, "switch", *([] if exists else ["-c"]), branch)
    except RuntimeError as e:
        if stashed:
            _git(project, "stash", "pop", check=False)
        raise ValueError(str(e)) from e
