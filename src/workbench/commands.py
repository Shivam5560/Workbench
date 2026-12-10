"""What a prompt box offers after `/`: the commands and skills an agent has for a project.

Claude Code reports its own list (custom commands, skills, plugin commands) when a session starts, without a model
call. Codex and Copilot run without their terminal UI, where slash commands don't exist, so their skills folders
are read instead and a skill is named the way each agent expects ($name for Codex, in words for Copilot).
"""
from __future__ import annotations

import re
from pathlib import Path

# Claude Code commands that only act on its terminal UI or account; they do nothing in a step.
INTERACTIVE = {
    "add-dir", "advisor", "agents", "auto-mode-setup", "autocompact", "bug", "clear", "color", "compact", "config",
    "context", "cost", "design", "design-consent", "design-revoke", "doctor", "effort", "exit", "export",
    "extra-usage", "fast", "feedback", "focus", "goal", "heapdump", "help", "hooks", "ide", "import", "insights",
    "install-github-app", "list-agents", "login", "logout", "loop", "mcp", "memory", "model", "output-style",
    "permissions", "plugin", "recap", "release-notes", "reload-plugins", "reload-skills", "rename", "resume",
    "rewind", "schedule", "status", "statusline", "team-onboarding", "terminal-setup", "theme", "ultrareview",
    "upgrade", "usage", "usage-credits", "vim", "workflow-launch-exec",
}


def claude_list(info_commands: list[dict]) -> list[dict]:
    """Claude Code's own command list, without the ones that only work in its terminal UI."""
    out = []
    for c in info_commands:
        name = str(c.get("name") or "")
        if not name or name.startswith("_") or name in INTERACTIVE:
            continue
        out.append({"name": name, "description": str(c.get("description") or ""),
                    "hint": str(c.get("argumentHint") or ""), "insert": f"/{name} "})
    return out


_FRONT = re.compile(r"\A---\s*\n(.*?)\n---", re.S)


def _field(front: str, key: str) -> str:
    m = re.search(rf"^{key}:\s*(.*)$", front, re.M)
    return m.group(1).strip().strip("\"'") if m else ""


def read_skills(dirs: list[Path]) -> list[dict]:
    """name and description from each <dir>/<skill>/SKILL.md; the first folder that names a skill wins."""
    seen: dict[str, dict] = {}
    for d in dirs:
        try:
            files = sorted(d.glob("*/SKILL.md"))
        except OSError:
            continue
        for f in files:
            try:
                m = _FRONT.match(f.read_text(encoding="utf-8", errors="replace")[:8000])
            except OSError:
                continue
            front = m.group(1) if m else ""
            name = _field(front, "name") or f.parent.name
            if name not in seen:
                seen[name] = {"name": name, "description": _field(front, "description"), "hint": ""}
    return list(seen.values())


def skill_dirs(agent: str, project: Path, home: Path | None = None) -> list[Path]:
    home = home or Path.home()
    if agent == "codex":
        return [project / ".codex" / "skills", project / ".agents" / "skills", home / ".codex" / "skills",
                home / ".agents" / "skills"]
    if agent == "github-copilot":
        return [project / ".github" / "skills", project / ".copilot" / "skills", home / ".copilot" / "skills"]
    return []


def skills_for(agent: str, project: Path, home: Path | None = None) -> list[dict]:
    """Codex names a skill as $name; Copilot has no syntax for it, so the prompt asks for it in words."""
    out = []
    for s in read_skills(skill_dirs(agent, project, home)):
        s["insert"] = f"${s['name']} " if agent == "codex" else f"Use the {s['name']} skill. "
        out.append(s)
    return out


if __name__ == "__main__":  # self-check
    assert claude_list([{"name": "clear"}, {"name": "code-review", "description": "d", "argumentHint": "[pr]"},
                        {"name": "__x"}]) == [{"name": "code-review", "description": "d", "hint": "[pr]",
                                               "insert": "/code-review "}]
    print("ok")
