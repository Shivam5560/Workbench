"""The only thing workbench writes into a project besides pipelines: 'always allow' rules."""
from __future__ import annotations

import json
from pathlib import Path


def rule_for(tool: str, input: dict) -> str:
    if tool == "Bash":
        words = str(input.get("command", "")).split()
        if words:
            return f"Bash({words[0]} *)"
    return tool


def add_allow(project: Path, rule: str) -> Path:
    f = project / ".claude" / "settings.local.json"
    data: dict = {}
    if f.exists():
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise ValueError(f"{f} is not valid JSON; refusing to overwrite") from e
    perms = data.get("permissions", {}) if isinstance(data, dict) else None
    allow = perms.get("allow", []) if isinstance(perms, dict) else None
    if not isinstance(allow, list):
        raise ValueError(f"{f} has an unexpected shape; refusing to overwrite")
    if rule not in allow:
        allow.append(rule)
    perms["allow"] = allow
    data["permissions"] = perms
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes((json.dumps(data, indent=2) + "\n").encode("utf-8"))
    return f
