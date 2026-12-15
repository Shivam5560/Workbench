"""Run values: validate against typed fields, copy picked files, build the prompt head."""
from __future__ import annotations

import shutil
from collections import Counter
from pathlib import Path
from typing import Any

from .pipeline import InputField

MB = 1024 * 1024
FILE_LIMIT = 50 * MB
RUN_LIMIT = 200 * MB


class InputError(ValueError):
    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


def inputs_dir(home: Path, run_id: int) -> Path:
    return home / "runs" / str(run_id) / "inputs"


def _list_of_str(f: InputField, v: Any) -> list[str]:
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise InputError(f.id, f"{f.label} must be a list of text")
    return v


def check_values(fields: list[InputField], values: dict[str, Any], trusted: set[str],
                 room: int = RUN_LIMIT) -> dict[str, Any]:
    by_id = {f.id: f for f in fields}
    for k in values:
        if k not in by_id:
            raise InputError(k, f"unknown field {k!r}")
    out: dict[str, Any] = {}
    total = 0
    for f in fields:
        v = values.get(f.id)
        if f.kind == "yesno":
            if v is None:
                if f.required:
                    raise InputError(f.id, f"{f.label} is required")
                continue
            if not isinstance(v, bool):
                raise InputError(f.id, f"{f.label} must be true or false")
            out[f.id] = v
            continue
        if f.kind in ("text", "longtext", "choice"):
            if v is not None and not isinstance(v, str):
                raise InputError(f.id, f"{f.label} must be text")
            v = (v or "").strip()
        else:
            v = [] if v is None else _list_of_str(f, v)
        if not v:
            if f.required:
                raise InputError(f.id, f"{f.label} is required")
            continue
        labels = {o.label for o in f.options}
        if f.kind == "choice" and v not in labels:
            raise InputError(f.id, f"{v!r} is not one of the options for {f.label}")
        if f.kind == "multichoice":
            for x in v:
                if x not in labels:
                    raise InputError(f.id, f"{x!r} is not one of the options for {f.label}")
        if f.kind == "links":
            for x in v:
                if not x.startswith(("http://", "https://")):
                    raise InputError(f.id, f"{x!r} must be an http or https link")
        if f.kind == "files":
            for x in v:
                p = Path(x)
                if str(p.resolve()) not in trusted:
                    raise InputError(f.id, f"{x} was not picked in this app")
                if not p.is_file():
                    raise InputError(f.id, f"{x} not found")
                size = p.stat().st_size
                if size > FILE_LIMIT:
                    raise InputError(f.id, f"{p.name} is over {FILE_LIMIT // MB} MB")
                total += size
                if total > room:
                    raise InputError(f.id, f"files are over {RUN_LIMIT // MB} MB for this run")
        out[f.id] = v
    return out


def copy_files(fields: list[InputField], values: dict[str, Any], dest: Path) -> dict[str, Any]:
    out = dict(values)
    for f in fields:
        if f.kind != "files" or f.id not in values:
            continue
        copied = []
        for x in values[f.id]:
            dest.mkdir(parents=True, exist_ok=True)
            src = Path(x)
            target, n = dest / src.name, 1
            while target.exists():
                n += 1
                target = dest / f"{src.stem}-{n}{src.suffix}"
            shutil.copy2(src, target)
            copied.append(str(target.resolve()))
        out[f.id] = copied
    return out


# A long text value (a pasted BRD) goes into every step's prompt, and continuing sessions hold it more than once.
# Run 2's 6,859-character requirement was in 16 prompts. Above this length the prompt names a file instead.
LONG_INPUT = 1500


def prompt_head(title: str, fields: list[InputField], values: dict[str, Any], files: Path | None = None) -> str:
    """The title and the run's values. With `files` (the run's inputs folder), a long text value is written there
    and the prompt gives its path and first lines."""
    shared = {k for k, n in Counter(f.label for f in fields).items() if n > 1}
    lines = []
    for f in fields:
        v = values.get(f.id)
        if v is None:  # unset or cleared
            continue
        label = f"{f.label} [{f.id}]" if f.label in shared else f.label
        if f.kind == "files":
            label += " (read-only copies)"
        text = ("Yes" if v else "No") if f.kind == "yesno" else ", ".join(v) if isinstance(v, list) else v
        if files is not None and isinstance(text, str) and len(text) > LONG_INPUT:
            kept = files / "_text" / f"{f.id}.md"  # apart from copied files, which keep their own names
            kept.parent.mkdir(parents=True, exist_ok=True)
            kept.write_text(text, encoding="utf-8")
            text = (f"{len(text):,} characters, in full in `{kept}` (read it when your task needs it). "
                    f"It starts: {text[:300].strip()} …")
        lines.append(f"- {label}: {text}")
    return f"Run: {title}" + ("\nInputs:\n" + "\n".join(lines) if lines else "")
