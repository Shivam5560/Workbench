import os
from pathlib import Path

import pytest

from workbench import paths


def test_app_home_respects_env(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKBENCH_HOME", str(tmp_path / "h"))
    assert paths.app_home() == tmp_path / "h" and (tmp_path / "h").is_dir()


@pytest.mark.skipif(os.name != "nt", reason="windows case-insensitivity")
def test_project_key_stable_for_case_on_windows(tmp_path):
    assert paths.project_key(tmp_path) == paths.project_key(Path(str(tmp_path).upper()))


def test_project_key_is_12_hex(tmp_path):
    k = paths.project_key(tmp_path)
    assert len(k) == 12 and int(k, 16) >= 0
