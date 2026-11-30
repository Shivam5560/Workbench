"""Other machines a check station can run on, over SSH (docs/superpowers/specs/2026-12-01-machines-design.md).

Machines are this computer's own settings: a pipeline names one and can never supply a host. Sign-in is the person's
ssh config, agent and keys (BatchMode, so nothing ever prompts); WORKBENCH_SSH replaces the ssh command. The other
end needs a POSIX sh and tar."""
from __future__ import annotations

import asyncio
import hashlib
import io
import os
import re
import shlex
import socket
import subprocess
import tarfile
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from workbench.procs import kill_tree
from workbench.security import is_secret_path
from workbench.store import Store

DEFAULT_FOLDER = ".workbench/work"  # under the remote home
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
# an ssh destination: alias, user@host or ssh://user@host:port. No leading dash (ssh would read an option).
_HOST = re.compile(r"^(?!-)(ssh://)?([A-Za-z0-9._-]+@)?[A-Za-z0-9._\[\]:-]+/?$")
_SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", "target", "build", "dist", ".gradle", ".next"}
_SAMPLES = (".example", ".sample", ".template")  # .env.example and friends hold no secrets
_MANIFEST = ".workbench-files"
_OUTPUT_KEPT = 200_000


class MachineError(Exception):
    """The machine couldn't be used (as opposed to the command failing on it)."""


@dataclass(frozen=True)
class Machine:
    name: str
    host: str
    folder: str


def all_machines(store: Store) -> dict[str, Machine]:
    return {n: Machine(n, m["host"], m["folder"]) for n, m in store.get_setting("machines", {}).items()}


def save(store: Store, name: str, host: str, folder: str) -> Machine:
    name, host, folder = name.strip(), host.strip(), folder.strip().rstrip("/") or DEFAULT_FOLDER
    if not NAME.match(name):
        raise ValueError("A machine's name is letters, digits, dot, dash or underscore, up to 40.")
    if not _HOST.match(host):
        raise ValueError("The SSH destination is an alias from your ssh config, user@host, or ssh://user@host:port.")
    if folder.startswith(("-", "~")) or any(c in folder for c in "\n\r\0"):
        raise ValueError("The folder is a path on that machine, absolute or relative to its home (without ~).")
    m = Machine(name, host, folder)
    saved = store.get_setting("machines", {})
    saved[name] = {k: v for k, v in asdict(m).items() if k != "name"}
    store.set_setting("machines", saved)
    return m


def remove(store: Store, name: str) -> None:
    saved = store.get_setting("machines", {})
    saved.pop(name, None)
    store.set_setting("machines", saved)


def files_to_send(root: Path) -> tuple[list[str], list[str]]:
    """(files to copy, secret-named files held back). In git: tracked and untracked files that aren't ignored."""
    def git(*args: str) -> list[str] | None:
        r = subprocess.run(["git", "-C", str(root), "ls-files", "-z", *args], capture_output=True)
        return None if r.returncode else [p for p in r.stdout.decode("utf-8", "surrogateescape").split("\0") if p]

    found = git("--cached", "--others", "--exclude-standard")
    if found is None:
        found = []
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in _SKIP]
            found += [(Path(d) / f).relative_to(root).as_posix() for f in files]
    else:
        found += git("--cached", "--recurse-submodules") or []
    send, left = [], []
    for rel in sorted(set(found)):
        f = root / rel
        if "\n" in rel or not (f.is_symlink() or f.is_file()):  # deleted, or a submodule's own entry
            continue
        (left if is_secret_path(rel) and not rel.endswith(_SAMPLES) else send).append(rel)
    return send, left


def remote_dir(m: Machine, cwd: Path) -> str:
    """One folder per computer and run folder, so build output stays for the next run."""
    mark = hashlib.sha1(f"{socket.gethostname()}:{cwd.resolve()}".encode()).hexdigest()[:10]
    return f"{m.folder}/{re.sub(r'[^A-Za-z0-9._-]', '-', cwd.name)}-{mark}"


def _pack(root: Path, files: list[str]) -> Path:
    fd, name = tempfile.mkstemp(suffix=".tar.gz")
    os.close(fd)
    with tarfile.open(name, "w:gz", compresslevel=1) as tar:
        for rel in files:
            tar.add(root / rel, arcname=rel, recursive=False)
        listing = "".join(f"{rel}\n" for rel in files).encode("utf-8", "surrogateescape")
        info = tarfile.TarInfo(_MANIFEST + ".new")
        info.size = len(listing)
        tar.addfile(info, io.BytesIO(listing))
    return Path(name)


def _argv(m: Machine, script: str) -> list[str]:
    ssh = shlex.split(os.environ.get("WORKBENCH_SSH") or "ssh")
    return [*ssh, "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=15",
            "-o", "ServerAliveCountMax=4", "--", m.host, "sh -c " + shlex.quote(script)]


async def _start(m: Machine, script: str, stdin):
    try:
        return await asyncio.create_subprocess_exec(
            *_argv(m, script), stdin=stdin, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            start_new_session=os.name != "nt")
    except OSError as e:
        raise MachineError(f"Couldn't start ssh: {e}") from e


async def _tail(stream) -> str:
    """Everything the command printed, keeping only the end of a long log."""
    kept = b""
    while chunk := await stream.read(65536):
        kept = (kept + chunk)[-_OUTPUT_KEPT:]
    return kept.decode("utf-8", errors="replace")


async def _copy(m: Machine, d: str, archive: Path) -> None:
    q = shlex.quote(d)
    # files sent last time go first, so a deletion here is a deletion there; whatever the build made stays
    script = (f"set -e; mkdir -p {q}; cd {q}; "
              f"if [ -f {_MANIFEST} ]; then while IFS= read -r f; do rm -f -- \"./$f\"; done < {_MANIFEST}; fi; "
              f"tar -xzf -; mv {_MANIFEST}.new {_MANIFEST}")
    with archive.open("rb") as h:
        proc = await _start(m, script, h)
        try:
            out = await _tail(proc.stdout)
            code = await proc.wait()
        except BaseException:
            kill_tree(proc)
            raise
    if code:
        raise MachineError(f"Couldn't copy the files to {m.name}: {out.strip()[-500:] or f'ssh exited with {code}'}")


def _watched(d: str, command: str) -> str:
    """Runs `command` in its own process group and ends the group when ssh's input closes (Stop, or a lost link)."""
    c = shlex.quote(command)
    return (f"cd {shlex.quote(d)} || exit 125; exec 3<&0; "
            f"if command -v setsid >/dev/null 2>&1; then setsid sh -c {c} </dev/null 3<&- & "
            f"else set -m 2>/dev/null; sh -c {c} </dev/null 3<&- & fi; child=$!; set +m 2>/dev/null; "
            "( cat <&3; kill -TERM -$child || kill -TERM $child; sleep 5; kill -KILL -$child ) >/dev/null 2>&1 & "
            "watch=$!; { wait $child; } 2>/dev/null; code=$?; kill $watch 2>/dev/null; exit $code")


_busy: dict[str, asyncio.Lock] = {}  # one copy-and-run at a time per remote folder


async def run_check(m: Machine, cwd: Path, command: str, on_sent=None) -> tuple[int, str, list[str]]:
    """Copies the run's files to the machine and runs the command there. (exit code, output, files held back)."""
    d = remote_dir(m, cwd)
    async with _busy.setdefault(f"{m.host}:{d}", asyncio.Lock()):
        files, left = await asyncio.to_thread(files_to_send, cwd)
        try:
            archive = await asyncio.to_thread(_pack, cwd, files)
        except OSError as e:
            raise MachineError(f"Couldn't pack the files: {e}") from e
        try:
            await _copy(m, d, archive)
        finally:
            archive.unlink(missing_ok=True)
        if on_sent:
            await on_sent(len(files))
        proc = await _start(m, _watched(d, command), asyncio.subprocess.PIPE)  # held open: closing it means stop
        try:
            out = await _tail(proc.stdout)
            code = await proc.wait()
        finally:
            proc.stdin.close()
            kill_tree(proc)
    if code == 255:  # ssh's own failure code
        raise MachineError(f"Lost the connection to {m.name}: {out.strip()[-500:]}")
    return code, out, left


async def probe(m: Machine, timeout: float = 20.0) -> dict:
    """Can we sign in, is there tar, can we write the folder?"""
    q = shlex.quote(m.folder)
    script = (f"set -e; command -v tar >/dev/null || {{ echo 'tar is missing' >&2; exit 1; }}; "
              f"mkdir -p {q}; cd {q}; test -w .; uname -sm; pwd")
    proc = None
    try:
        proc = await _start(m, script, asyncio.subprocess.DEVNULL)
        out = await asyncio.wait_for(_tail(proc.stdout), timeout)
        code = await proc.wait()
    except (MachineError, asyncio.TimeoutError) as e:
        if proc:
            kill_tree(proc)
        return {"ok": False, "system": "", "folder": "", "error": str(e) or "It took too long to answer."}
    lines = [x for x in out.splitlines() if x.strip()]
    if code or len(lines) < 2:
        return {"ok": False, "system": "", "folder": "", "error": out.strip()[-500:] or f"ssh exited with {code}"}
    return {"ok": True, "system": lines[-2], "folder": lines[-1], "error": ""}
