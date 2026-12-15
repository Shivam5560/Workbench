"""The SDLC pipeline Workbench ships (`starter/`): copied into a project when you add it."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from .pipeline import list_pipelines

STARTER = Path(__file__).parent / "starter"
# Its stations use these plugins' skills and MCP servers. Steps load the project's settings (`context: project`),
# not your personal plugins, so the project enables the ones you have installed.
PLUGINS = ("superpowers@claude-plugins-official", "ponytail@ponytail", "impeccable@impeccable",
           "taste-skill@taste-skill", "ui-ux-pro-max@ui-ux-pro-max-skill", "playwright@claude-plugins-official",
           "atlassian-mcp@anthropic-plugin-directory")


class StarterExists(Exception):
    pass


class OutsideProject(Exception):
    pass


def install(project: Path) -> dict:
    """Copy sdlc.yaml and its prompt folder into .claude/pipelines. It becomes the default pipeline unless one is
    already. Returns the file, the plugins the project now enables, and those you don't have installed."""
    root = project.resolve()
    dest = (project / ".claude" / "pipelines").resolve()
    if not dest.is_relative_to(root):  # a symlinked .claude or pipelines folder must not write outside
        raise OutsideProject(f"{project / '.claude' / 'pipelines'} leads outside the project.")
    if (dest / "sdlc.yaml").exists() or (dest / "sdlc").exists():
        raise StarterExists("This project already has .claude/pipelines/sdlc.yaml or its sdlc folder.")
    text = (STARTER / "sdlc.yaml").read_text(encoding="utf-8")
    if any(p.default for _, p in list_pipelines(project)[0]):
        text = text.replace("\ndefault: true\n", "\ndefault: false\n", 1)
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copytree(STARTER / "sdlc", dest / "sdlc")
    (dest / "sdlc.yaml").write_text(text, encoding="utf-8")
    have, note = _enable_plugins(project)
    return {"file": ".claude/pipelines/sdlc.yaml", "plugins": have,
            "missing": [p for p in PLUGINS if p not in have], **({"note": note} if note else {})}


def _enable_plugins(project: Path) -> tuple[list[str], str | None]:
    mine = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"
    try:
        installed = json.loads(mine.read_text(encoding="utf-8")).get("enabledPlugins")
    except (OSError, ValueError, AttributeError):
        installed = None
    have = [p for p in PLUGINS if isinstance(installed, dict) and installed.get(p)]
    if not have:
        return [], None
    f = (project / ".claude" / "settings.json").resolve()
    if not f.is_relative_to(project.resolve()):
        return [], f"{project / '.claude' / 'settings.json'} leads outside the project, so no plugins were enabled."
    try:
        data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except (OSError, ValueError) as e:
        return [], f"{f} could not be read ({e}), so no plugins were enabled for the project."
    if not isinstance(data, dict):
        return [], f"{f} is not a JSON object, so no plugins were enabled for the project."
    on = data.setdefault("enabledPlugins", {})
    if not isinstance(on, dict):
        return [], f"enabledPlugins in {f} is not a JSON object, so no plugins were enabled for the project."
    if all(p in on for p in have):
        return have, None
    for p in have:
        on.setdefault(p, True)  # a plugin the project turned off stays off
    f.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return have, None
