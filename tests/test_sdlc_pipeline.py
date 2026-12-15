"""The sdlc pipeline Workbench ships (src/workbench/starter): it loads, and its freeze check scopes later rounds to the fix."""
import subprocess
from pathlib import Path

from workbench.pipeline import flat_steps, load_pipeline

SDLC = Path(__file__).parent.parent / "src" / "workbench" / "starter" / "sdlc.yaml"


def sh(cwd, cmd):
    return subprocess.run(["sh", "-c", cmd], cwd=cwd, capture_output=True, text=True, check=True).stdout


def test_freeze_writes_only_the_fix_in_later_rounds(tmp_path):
    freeze = next(s for s in flat_steps(load_pipeline(SDLC)) if s.id == "freeze").run
    sh(tmp_path, "git init -q && git config user.email t@t && git config user.name t && echo base > a.txt"
                 " && echo base > b.txt && git add . && git commit -qm base && mkdir .sdlc"
                 " && echo .sdlc/ >> .git/info/exclude && git rev-parse HEAD > .sdlc/base"
                 " && : > .sdlc/preexisting-untracked.txt")
    sh(tmp_path, "echo built > a.txt && echo built > b.txt && echo new > c.txt")
    out = sh(tmp_path, freeze)
    assert "fix round" not in out and not (tmp_path / ".sdlc" / "fix.patch").exists()
    sh(tmp_path, "echo fixed > b.txt && echo token > .env")  # the fix touches one file; a secret file stays out
    out = sh(tmp_path, freeze)
    assert "fix round: 1 files changed" in out
    assert (tmp_path / ".sdlc" / "fix-files.txt").read_text() == "b.txt\n"
    fix = (tmp_path / ".sdlc" / "fix.patch").read_text()
    assert "+fixed" in fix and "a.txt" not in fix
    assert "c.txt" in (tmp_path / ".sdlc" / "change.patch").read_text()  # the whole change is still there
    assert sh(tmp_path, "git status --porcelain") == " M a.txt\n M b.txt\n?? .env\n?? c.txt\n"  # nothing staged
