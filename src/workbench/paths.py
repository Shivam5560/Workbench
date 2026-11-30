import hashlib
import os
from pathlib import Path


def app_home() -> Path:
    home = Path(os.environ.get("WORKBENCH_HOME") or Path.home() / ".workbench")
    home.mkdir(parents=True, exist_ok=True)
    return home


def project_key(path: Path) -> str:
    s = str(Path(path).resolve())
    if os.name == "nt":
        s = s.lower()
    return hashlib.sha1(s.encode()).hexdigest()[:12]
