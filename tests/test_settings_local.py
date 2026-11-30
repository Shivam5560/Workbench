import json

import pytest

from workbench.settings_local import add_allow, rule_for


def test_rule_for_bash_uses_first_word():
    assert rule_for("Bash", {"command": "mvn -q -pl pricing test"}) == "Bash(mvn *)"


def test_rule_for_other_tool_and_empty_bash():
    assert rule_for("Edit", {"file_path": "a"}) == "Edit"
    assert rule_for("Bash", {}) == "Bash"


def test_add_allow_merges_existing(tmp_path):
    f = tmp_path / ".claude/settings.local.json"
    f.parent.mkdir()
    f.write_text('{"model":"x","permissions":{"allow":["Read"]}}')
    add_allow(tmp_path, "Bash(mvn *)")
    add_allow(tmp_path, "Bash(mvn *)")
    assert json.loads(f.read_text()) == {"model": "x", "permissions": {"allow": ["Read", "Bash(mvn *)"]}}
    assert f.read_text().endswith("}\n") and '\n  "model"' in f.read_text()


def test_add_allow_creates_file_in_path_with_spaces(tmp_path):
    proj = tmp_path / "my proj"
    proj.mkdir()
    out = add_allow(proj, "Read")
    assert out == proj / ".claude" / "settings.local.json"
    assert json.loads(out.read_text()) == {"permissions": {"allow": ["Read"]}}


def test_add_allow_keeps_other_permission_keys(tmp_path):
    f = tmp_path / ".claude/settings.local.json"
    f.parent.mkdir()
    f.write_text('{"permissions":{"deny":["Read(.env)"]}}')
    add_allow(tmp_path, "Read")
    assert json.loads(f.read_text())["permissions"] == {"deny": ["Read(.env)"], "allow": ["Read"]}


@pytest.mark.parametrize("bad", ["{not json", "[]", '{"permissions": 3}', '{"permissions":{"allow":"x"}}'])
def test_add_allow_refuses_to_overwrite_malformed(tmp_path, bad):
    f = tmp_path / ".claude/settings.local.json"
    f.parent.mkdir()
    f.write_text(bad)
    with pytest.raises(ValueError):
        add_allow(tmp_path, "Read")
    assert f.read_text() == bad
