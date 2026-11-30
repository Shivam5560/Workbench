import os
import re

import pytest

from workbench.linked import (LinkedFolder, check_folder, folder_of, linked_folders, saved, set_access,
                              step_folders, suggest)
from workbench.store import Store


@pytest.fixture
def tree(tmp_path):
    proj = tmp_path / "broker"
    proj.mkdir()
    (tmp_path / "broker-frontend").mkdir()
    (tmp_path / "contracts").mkdir()
    (proj / "src").mkdir()
    (proj / "CLAUDE.md").write_text(
        "# Notes\nThe frontend lives in ../broker-frontend.\nSee `../missing-repo` and src/ and /api/runs.\n"
        "Docs: https://example.com/a/b\n", encoding="utf-8")
    return proj.resolve()


def test_suggest_from_claude_md(tree):
    [f] = suggest(tree)
    assert f.path == (tree.parent / "broker-frontend").resolve()
    assert (f.shown, f.access, f.source, f.name) == ("../broker-frontend", "ask", "From CLAUDE.md, line 2", "broker-frontend")
    assert f.quote == "The frontend lives in ../broker-frontend."


def test_saved_folder_wins_over_suggestion_and_keeps_its_source(tree, tmp_path):
    store = Store(tmp_path / "home")
    fe = tree.parent / "broker-frontend"
    f = set_access(store, tree, fe, "read")
    assert (f.access, f.source) == ("read", "From CLAUDE.md, line 2")
    set_access(store, tree, tree.parent / "contracts", "never")
    got = linked_folders(store, tree)
    assert [(x.shown, x.access, x.source) for x in got] == [
        ("../broker-frontend", "read", "From CLAUDE.md, line 2"), ("../contracts", "never", "Added by you")]
    set_access(store, tree, fe, "rw")
    assert [x.access for x in saved(store, tree)] == ["rw", "never"]


def test_set_access_rejects_unknown_level(tree, tmp_path):
    with pytest.raises(ValueError):
        set_access(Store(tmp_path / "home"), tree, tree.parent / "contracts", "maybe")


@pytest.mark.parametrize("raw,msg", [
    ("../nope", "Folder not found: ../nope"), ("  ", "Folder not found:   "),
    ("src", "That folder is inside this project, so its agents can already reach it."),
    (".", "That folder is inside this project, so its agents can already reach it.")])
def test_check_folder_refuses(tree, raw, msg):
    with pytest.raises(ValueError, match=re.escape(msg)):
        check_folder(tree, raw)


def test_check_folder_accepts_sibling_and_absolute(tree):
    c = (tree.parent / "contracts").resolve()
    assert check_folder(tree, "../contracts") == c == check_folder(tree, str(c))


def test_step_folders_by_name_or_shown(tree):
    a = LinkedFolder(tree.parent / "broker-frontend", "../broker-frontend", "ask", "x")
    b = LinkedFolder(tree.parent / "contracts", "../contracts", "read", "x")
    assert step_folders([a, b], ["broker-frontend", "../contracts", "nope", "contracts"]) == ([a, b], ["nope"])
    assert step_folders([a, b], []) == ([], [])


def test_folder_of_paths_and_globs(tree):
    fe = (tree.parent / "broker-frontend").resolve()
    a = LinkedFolder(fe, "../broker-frontend", "ask", "x")
    assert folder_of("../broker-frontend/src/App.tsx", tree, [a]) == a
    assert folder_of(str(fe / "x"), tree, [a]) == a
    assert folder_of("../broker-frontend/**/*.ts", tree, [a]) == a
    assert folder_of("src/app.py", tree, [a]) is None
    assert folder_of("-la", tree, [a]) is None
    assert folder_of("../broker-frontend-old/x", tree, [a]) is None
    assert folder_of("anything", tree, []) is None


def test_folder_of_picks_the_deepest_folder(tree):
    """I2: a never folder nested in a read-and-write folder wins, whatever the saved order."""
    mono = (tree.parent / "mono").resolve()
    outer = LinkedFolder(mono, "../mono", "rw", "x")
    inner = LinkedFolder(mono / "secret", str(mono / "secret"), "never", "x")
    assert folder_of("../mono/secret/k", tree, [outer, inner]) == inner
    assert folder_of("../mono/a", tree, [outer, inner]) == outer


def test_folder_containing_the_project_is_refused(tree, tmp_path):
    """I3: linking a parent of the project would cover every file in the project."""
    for raw in ("..", str(tree.parent), str(tmp_path)):
        with pytest.raises(ValueError, match="^That folder contains this project.$"):
            check_folder(tree, raw)
    (tree / "AGENTS.md").write_text(f"Repos live in {tree.parent.as_posix()}/ and ../contracts\n", encoding="utf-8")
    assert [f.shown for f in suggest(tree)] == ["../broker-frontend", "../contracts"]


@pytest.mark.skipif(os.name != "nt", reason="backslash paths are Windows paths")
def test_suggest_reads_backslash_paths(tree):
    """M1: Windows CLAUDE.md files often write backslash paths."""
    note = "Frontend: ..\\broker-frontend\nContracts: " + str(tree.parent / "contracts") + "\n"
    (tree / "CLAUDE.md").write_text(note, encoding="utf-8")
    assert [f.shown for f in suggest(tree)] == ["../broker-frontend", "../contracts"]
