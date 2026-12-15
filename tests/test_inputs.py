from pathlib import Path

import pytest

from workbench.inputs import MB, InputError, check_values, copy_files, prompt_head
from workbench.pipeline import InputField

OPTS = ["Low", "Medium"]
FIELDS = [
    InputField(id="jira", label="Jira ticket", kind="text"),
    InputField(id="request", label="Request", kind="longtext"),
    InputField(id="links", label="Links", kind="links"),
    InputField(id="docs", label="Docs", kind="files"),
    InputField(id="depth", label="Review depth", kind="choice", options=OPTS),
    InputField(id="tags", label="Tags", kind="multichoice", options=OPTS),
    InputField(id="ok", label="Ready", kind="yesno"),
]
REQ = [InputField(id="depth", label="Depth", kind="choice", required=True, options=OPTS)]


def test_check_values_cleans_and_drops_empty_optionals():
    assert check_values(FIELDS, {"jira": "ABC-1", "request": "", "links": []}, set()) == {"jira": "ABC-1"}
    assert check_values(FIELDS, {"ok": False}, set()) == {"ok": False}


@pytest.mark.parametrize("fields,values,field,msg", [
    (FIELDS, {"nope": "x"}, "nope", "unknown field"),
    (REQ, {}, "depth", "is required"),
    (FIELDS, {"depth": "Huge"}, "depth", "not one of the options"),
    (FIELDS, {"links": ["file:///etc/passwd"]}, "links", "http or https"),
    (FIELDS, {"links": ["javascript:alert(1)"]}, "links", "http or https"),
    (FIELDS, {"tags": ["Low", "Nope"]}, "tags", "not one of the options"),
    (FIELDS, {"ok": "yes"}, "ok", "true or false"),
])
def test_check_values_refuses(fields, values, field, msg):
    with pytest.raises(InputError) as e:
        check_values(fields, values, set())
    assert e.value.field == field and msg in str(e.value)


def test_files_must_be_picked_exist_and_fit(tmp_path):
    f = [InputField(id="docs", label="Docs", kind="files")]
    p = tmp_path / "a.txt"
    p.write_text("x")
    with pytest.raises(InputError, match="was not picked"):
        check_values(f, {"docs": [str(p)]}, set())
    ok = {str(p.resolve())}
    assert check_values(f, {"docs": [str(p)]}, ok) == {"docs": [str(p)]}
    p.unlink()
    with pytest.raises(InputError, match="not found"):
        check_values(f, {"docs": [str(p)]}, ok)
    big = tmp_path / "big"
    with big.open("wb") as fh:
        fh.truncate(50 * MB + 1)
    with pytest.raises(InputError, match="over 50 MB"):
        check_values(f, {"docs": [str(big)]}, {str(big.resolve())})
    a, b = tmp_path / "a30", tmp_path / "b30"
    for q in (a, b):
        with q.open("wb") as fh:
            fh.truncate(30 * MB)
    with pytest.raises(InputError, match="over 200 MB"):
        check_values(f, {"docs": [str(a), str(b)]}, {str(a.resolve()), str(b.resolve())}, room=50 * MB)


def test_copy_files_renames_clashes(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a, b = tmp_path / "a" / "spec.pdf", tmp_path / "b" / "spec.pdf"
    a.write_text("A")
    b.write_text("B")
    dest = tmp_path / "out" / "inputs"
    f = [InputField(id="docs", label="Docs", kind="files")]
    res = copy_files(f, {"docs": [str(a), str(b)], "x": 1}, dest)
    assert [Path(x).name for x in res["docs"]] == ["spec.pdf", "spec-2.pdf"]
    assert res["x"] == 1 and a.read_text() == "A" and b.read_text() == "B"
    assert (dest / "spec-2.pdf").read_text() == "B"


def test_prompt_head_layout():
    assert prompt_head("T", FIELDS, {}) == "Run: T"
    assert prompt_head("T", FIELDS, {"jira": "ABC-123", "links": ["https://a", "https://b"],
                                     "docs": [r"C:\h\runs\4\inputs\spec.pdf"], "depth": "Medium", "ok": False}) == (
        "Run: T\nInputs:\n- Jira ticket: ABC-123\n- Links: https://a, https://b\n"
        "- Docs (read-only copies): C:\\h\\runs\\4\\inputs\\spec.pdf\n- Review depth: Medium\n- Ready: No")


def test_prompt_head_names_ids_for_shared_labels():
    f = [InputField(id="a", label="Notes", kind="text"), InputField(id="b", label="Notes", kind="text")]
    assert prompt_head("T", f, {"a": "x", "b": "y"}) == "Run: T\nInputs:\n- Notes [a]: x\n- Notes [b]: y"


def test_a_long_text_input_goes_to_a_file(tmp_path):
    from workbench.pipeline import InputField
    f = [InputField(id="req", label="Requirement", kind="text"), InputField(id="key", label="Key", kind="text")]
    brd = "# BRD\n" + "x" * 5000
    head = prompt_head("T", f, {"req": brd, "key": "ABC-1"}, tmp_path)
    kept = tmp_path / "_text" / "req.md"
    assert kept.read_text() == brd
    assert f"- Requirement: 5,006 characters, in full in `{kept}`" in head and "x" * 400 not in head
    assert "- Key: ABC-1" in head  # short values stay in the prompt
    assert prompt_head("T", f, {"req": brd}) .count("x") == 5000  # without a folder: as before
