"""Linked folders (D13): other repos a project's agents may reach, each with an access level.

Saved on this machine in the app-home settings table (never in the project), under linked:<project_key>."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from workbench.paths import project_key
from workbench.store import Store

Access = Literal["ask", "read", "rw", "never"]
ACCESS: tuple[str, ...] = ("ask", "read", "rw", "never")
NOTES = ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md")
# ../x, ..\x, ~/x, C:\x, /x: a path-looking word not glued to a word, dot, colon or slash before it (so no URLs)
_PATH = re.compile(r"(?<![\w.~:/\\-])((?:\.\.|~|[A-Za-z]:)?(?:[\\/][\w.\-]+)+)")


@dataclass(frozen=True)
class LinkedFolder:
    path: Path                # absolute, resolved
    shown: str                # "../name" for a sibling of the project, else the absolute path
    access: Access
    source: str               # "From CLAUDE.md, line 14" or "Added by you"
    quote: str | None = None  # the line that names it

    @property
    def name(self) -> str:
        return self.path.name


def _key(project: Path) -> str:
    return f"linked:{project_key(project)}"


def shown(project: Path, path: Path) -> str:
    return f"../{path.name}" if path.parent == Path(project).resolve().parent else str(path)


def _outside(project: Path, p: Path) -> bool:
    """Neither inside the project nor around it (a parent would cover every file in the project)."""
    return not p.is_relative_to(project) and not project.is_relative_to(p)


def _dir(project: Path, raw: str) -> Path | None:
    try:
        p = (project / Path(raw).expanduser()).resolve()
        return p if p.is_dir() else None
    except (OSError, RuntimeError, ValueError):
        return None


def suggest(project: Path) -> list[LinkedFolder]:
    """Folders outside the project, named in its CLAUDE.md or AGENTS.md, that exist on this machine."""
    project = Path(project).resolve()
    out: dict[Path, LinkedFolder] = {}
    for note in NOTES:
        f = project / note
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines() if f.is_file() else []
        except OSError:
            continue
        for n, line in enumerate(lines, 1):
            for m in _PATH.finditer(line):
                p = _dir(project, m.group(1).rstrip("."))
                if p is not None and p not in out and _outside(project, p):
                    out[p] = LinkedFolder(p, shown(project, p), "ask", f"From {note}, line {n}", line.strip()[:120])
    return list(out.values())


def saved(store: Store, project: Path) -> list[LinkedFolder]:
    project = Path(project).resolve()
    return [LinkedFolder(Path(r["path"]), shown(project, Path(r["path"])), r["access"], r["source"], r.get("quote"))
            for r in store.get_setting(_key(project), [])]


def linked_folders(store: Store, project: Path) -> list[LinkedFolder]:
    """Saved folders, then suggestions not saved yet (those ask each time)."""
    have = saved(store, project)
    known = {f.path for f in have}
    return have + [f for f in suggest(project) if f.path not in known]


def check_folder(project: Path, raw: str) -> Path:
    """A folder typed by hand, relative to the project or absolute. ValueError says what is wrong."""
    project = Path(project).resolve()
    p = _dir(project, raw.strip()) if raw.strip() else None
    if p is None:
        raise ValueError(f"Folder not found: {raw}")
    if p.is_relative_to(project):
        raise ValueError("That folder is inside this project, so its agents can already reach it.")
    if project.is_relative_to(p):
        raise ValueError("That folder contains this project.")
    return p


def set_access(store: Store, project: Path, path: Path, access: str) -> LinkedFolder:
    if access not in ACCESS:
        raise ValueError(f"access must be one of {ACCESS}, got {access!r}")
    project, path = Path(project).resolve(), Path(path).resolve()
    rows: list[dict] = store.get_setting(_key(project), [])
    row = next((r for r in rows if Path(r["path"]) == path), None)
    if row is None:
        hint = next((f for f in suggest(project) if f.path == path), None)
        row = {"path": str(path), "source": hint.source if hint else "Added by you", "quote": hint.quote if hint else None}
        rows.append(row)
    row["access"] = access
    store.set_setting(_key(project), rows)
    return LinkedFolder(path, shown(project, path), access, row["source"], row["quote"])  # type: ignore[arg-type]


def step_folders(folders: list[LinkedFolder], wanted: list[str]) -> tuple[list[LinkedFolder], list[str]]:
    """The project folders a step names in linked_folders (by folder name, as shown, or by path), and names not found."""
    hits: list[LinkedFolder] = []
    missing: list[str] = []
    for w in wanted:
        f = next((f for f in folders if w in (f.name, f.shown, str(f.path))), None)
        if f is None:
            missing.append(w)
        elif f not in hits:
            hits.append(f)
    return hits, missing


def fenced(folders: list[LinkedFolder], named: list[LinkedFolder]) -> list[LinkedFolder]:
    """The project's never and read-only folders a step does not name: Claude still enforces them (D13)."""
    have = {f.path for f in named}
    return [f for f in folders if f.access in ("never", "read") and f.path not in have]


def folder_of(target: str, cwd: Path, folders: list[LinkedFolder]) -> LinkedFolder | None:
    """The linked folder a tool's path argument points into (a glob by its fixed prefix), if any; the deepest wins,
    so a never folder nested in a read-and-write one stays never."""
    t = re.split(r"[*?\[{]", target, maxsplit=1)[0].strip()
    if not t or not folders:
        return None
    try:
        p = (Path(cwd) / Path(t).expanduser()).resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    hits = [f for f in folders if p.is_relative_to(f.path)]
    return max(hits, key=lambda f: len(f.path.parts), default=None)
