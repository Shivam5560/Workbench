import json
from pathlib import Path

import pytest
import yaml

from workbench.pipeline import PipelineError, parse_pipeline_text
from workbench.providers.claude import READ_LEAN, LEAN_TOOLS, ClaudeCodeProvider, carried_settings
from workbench.providers.copilot import CopilotProvider


def pipeline(*steps, **top):
    return parse_pipeline_text(yaml.safe_dump({"name": "P", **top, "steps": list(steps)}), Path("p.yaml"))


def step(i, **kw):
    return {"id": i, "name": i, "type": "agent", "prompt": "x", **kw}


def test_context_and_session_are_read_and_checked():
    p = pipeline(step("a"), step("b", session="continue", context="lean"), context="project")
    assert (p.context, p.steps[0].context, p.steps[1].context, p.steps[1].session) == ("project", None, "lean", "continue")
    with pytest.raises(PipelineError, match="parallel"):
        pipeline(step("a"), {"parallel": [step("b", session="continue"), step("c")]})
    with pytest.raises(PipelineError, match="only agent and action steps"):
        pipeline({"id": "c", "name": "C", "type": "check", "run": "exit 0", "context": "lean"})
    with pytest.raises(PipelineError):
        pipeline(step("a", context="tiny"))


def test_claude_uses_its_own_system_prompt_at_every_level(tmp_path):
    for level in ("full", "project", "lean"):
        o = ClaudeCodeProvider()._options(tmp_path, context=level)
        assert o.system_prompt == {"type": "preset", "preset": "claude_code", "exclude_dynamic_sections": True,
                                   "append": READ_LEAN}


def test_claude_context_levels(tmp_path, monkeypatch):
    monkeypatch.delenv("BASH_MAX_OUTPUT_LENGTH", raising=False)
    home = tmp_path / "claude"
    home.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    (home / "settings.json").write_text(json.dumps({
        "permissions": {"deny": ["Bash(rm *)"]}, "env": {"ANTHROPIC_API_KEY": "sk-secret"}, "apiKeyHelper": "/bin/k",
        "hooks": {"PreToolUse": [{"matcher": "Bash"}], "SessionStart": [{"x": 1}]},
        "enabledPlugins": {"big@one": True}}))
    p = ClaudeCodeProvider()
    full = p._options(tmp_path)
    assert full.setting_sources == ["user", "project", "local"] and full.settings is None and full.skills is None
    proj = p._options(tmp_path, context="project")
    assert proj.setting_sources == ["project", "local"] and not proj.strict_mcp_config and proj.tools is None
    # your guardrails and sign-in come along; your plugins and their hooks don't
    assert json.loads(proj.settings) == {"permissions": {"deny": ["Bash(rm *)"]}, "apiKeyHelper": "/bin/k",
                                         "hooks": {"PreToolUse": [{"matcher": "Bash"}]}}
    assert proj.env == {"ENABLE_CLAUDEAI_MCP_SERVERS": "false", "BASH_MAX_OUTPUT_LENGTH": "15000", "ANTHROPIC_API_KEY": "sk-secret"}  # never on the command line
    lean = p._options(tmp_path, context="lean")
    assert "ENABLE_CLAUDEAI_MCP_SERVERS" not in (full.env or {})
    assert lean.strict_mcp_config and lean.skills == [] and lean.tools == LEAN_TOOLS and "AskUserQuestion" in LEAN_TOOLS
    for o in (full, proj):  # exploring goes to Haiku, in a subagent that can't write or run anything
        scout = o.agents["Explore"]
        assert scout.model == "haiku" and scout.tools == ["Read", "Grep", "Glob"]
    assert lean.agents is None and full.env == {"BASH_MAX_OUTPUT_LENGTH": "15000"}
    assert lean.hooks["PreToolUse"]  # Workbench's own guards stay on


def test_no_user_settings_means_nothing_to_carry(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "none"))
    assert carried_settings() == (None, {})
    (tmp_path / "none").mkdir()
    (tmp_path / "none" / "settings.json").write_text("not json")
    with pytest.raises(RuntimeError, match="settings.json"):  # never drop someone's deny rules silently
        carried_settings()


def test_copilot_lean_leaves_out_tools_and_builtin_servers(tmp_path):
    p = CopilotProvider()
    full = p._args(tmp_path / "f.md", [], None)
    lean = p._args(tmp_path / "f.md", [], None, context="lean")
    assert "--disable-builtin-mcps" not in full and "--disable-builtin-mcps" in lean
    assert any(a.startswith("--excluded-tools=") and "web_fetch" in a for a in lean)
    assert p._args(tmp_path / "f.md", [], None, context="project") == full
