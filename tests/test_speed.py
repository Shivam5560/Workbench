"""Work that must not grow with a run's history on every request."""
from workbench.pipeline import load_pipeline


def test_transcript_can_send_only_what_is_new(store):
    for i in range(3):
        store.append_transcript(1, "a", {"n": i})
    assert [r["n"] for r in store.transcript(1, "a", 2)] == [2]
    assert store.transcript(1, "a", 3) == [] and len(store.transcript(1, "a")) == 3


def test_an_unchanged_pipeline_file_is_parsed_once_and_a_changed_one_again(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text("name: A\nsteps:\n- {id: a, name: A, type: check, run: x}\n")
    first = load_pipeline(f)
    assert load_pipeline(f) is first
    f.write_text("name: B\nsteps:\n- {id: a, name: A, type: check, run: x}\n")
    assert load_pipeline(f).name == "B"
