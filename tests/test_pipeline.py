from pathlib import Path

import pytest

from workbench.pipeline import (
    FieldOption, Parallel, PipelineError, Pipeline, all_fields, flat_steps, list_pipelines, load_pipeline,
    save_pipeline, station_numbers,
)

FIXTURES = Path(__file__).parent / "fixtures"
A = "  - id: a\n    name: A\n    type: agent\n    prompt: p\n"


def doc(*steps: str) -> str:
    return "name: x\nsteps:\n" + "".join(steps)


def test_loads_prototype_yaml():
    p = load_pipeline(FIXTURES / "jira-to-mr.yaml")
    assert p.name == "Jira to MR" and p.default and p.agent == "claude-code"
    assert [s.id for s in flat_steps(p)][:3] == ["fetch-ticket", "doc-review", "write-spec"]
    assert isinstance(p.steps[5], Parallel) and [s.id for s in p.steps[5].parallel] == ["implement", "write-tests"]
    assert next(s for s in flat_steps(p) if s.id == "code-review").agent == "codex"
    assert station_numbers(p)["open-mr"] == "11"


def test_invalid_yaml_reports_line(tmp_path):
    f = tmp_path / ".claude/pipelines/bad.yaml"
    f.parent.mkdir(parents=True)
    f.write_text("name: x\nsteps:\n  - id: a\n    type: agnt\n")
    with pytest.raises(PipelineError) as e:
        load_pipeline(f)
    assert e.value.line == 4 and "type" in e.value.message


def test_malformed_yaml_reports_line(tmp_path):
    f = tmp_path / "bad.yaml"
    f.write_text("name: x\nsteps: [\n")
    with pytest.raises(PipelineError) as e:
        load_pipeline(f)
    assert e.value.line is not None


@pytest.mark.parametrize("yaml_text,msg", [
    (doc(A, A), "duplicate id"),
    (doc(A, "  - id: g\n    name: G\n    type: gate\n    on_send_back: later\n",
         "  - id: later\n    name: L\n    type: gate\n"), "must point to an earlier step"),
    (doc("  - id: c\n    name: C\n    type: check\n"), "check needs run"),
    (doc("  - id: a\n    name: A\n    type: agent\n"), "needs prompt"),
    (doc("  - id: a\n    name: A\n    type: action\n"), "needs prompt"),
    (doc("  - parallel:\n" + "".join("  " + l + "\n" for l in A.splitlines())), "at least 2"),
    (doc("  - parallel:\n" + "".join("  " + l + "\n" for l in A.splitlines())
         + "    - id: g\n      name: G\n      type: gate\n"), "gate cannot run in parallel"),
    (doc("  - id: a b\n    name: A\n    type: agent\n    prompt: p\n"), "should match pattern"),
    (doc("  - id: -a\n    name: A\n    type: agent\n    prompt: p\n"), "should match pattern"),
    (doc("  - id: a__failed\n    name: A\n    type: agent\n    prompt: p\n"), "must not contain '__'"),
    (doc(A, "  - id: g\n    name: G\n    type: gate\n    on_sendback: a\n"), "Extra inputs are not permitted"),
    (doc("  - parallel:\n" + "".join("  " + l + "\n" for l in A.splitlines())
         + "    - id: b\n      name: B\n      type: agent\n      prompt: q\n    parallell: x\n"), "Extra inputs"),
    ("name: x\nagnet: codex\nsteps:\n" + A, "Extra inputs are not permitted"),
])
def test_validation_rules(tmp_path, yaml_text, msg):
    f = tmp_path / "p.yaml"
    f.write_text(yaml_text)
    with pytest.raises(PipelineError) as e:
        load_pipeline(f)
    assert msg in e.value.message


def test_send_back_into_parallel_group_is_allowed(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text(doc("  - parallel:\n" + "".join("  " + l + "\n" for l in A.splitlines())
                     + "    - id: b\n      name: B\n      type: agent\n      prompt: q\n",
                     "  - id: g\n    name: G\n    type: gate\n    on_send_back: b\n"))
    assert load_pipeline(f).steps[1].on_send_back == "b"


def test_stage_is_an_optional_label(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text(doc(A + "    stage: Build\n", "  - id: g\n    name: G\n    type: gate\n"))
    a, g = flat_steps(load_pipeline(f))
    assert (a.stage, g.stage) == ("Build", None)
    f.write_text(doc(A + "    stage: ''\n"))
    with pytest.raises(PipelineError):
        load_pipeline(f)


def test_list_pipelines_reads_all_agent_dirs_and_collects_errors(tmp_path):
    for d in (".claude", ".codex", ".github"):
        (tmp_path / d / "pipelines").mkdir(parents=True)
        (tmp_path / d / "pipelines" / "ok.yaml").write_text(doc(A))
    (tmp_path / ".claude/pipelines/bad.yaml").write_text("name: x\nsteps:\n  - id: a\n    type: agnt\n")
    ok, bad = list_pipelines(tmp_path)
    assert sorted(p.parent.parent.name for p, _ in ok) == [".claude", ".codex", ".github"]
    assert len(bad) == 1 and bad[0].path.name == "bad.yaml"


def test_list_pipelines_survives_unreadable_file(tmp_path):
    d = tmp_path / ".claude/pipelines"
    d.mkdir(parents=True)
    (d / "ok.yaml").write_text(doc(A))
    (d / "latin.yaml").write_bytes(b"name: caf\xc0\n")  # invalid UTF-8
    ok, bad = list_pipelines(tmp_path)
    assert [p.name for p, _ in ok] == ["ok.yaml"]
    assert len(bad) == 1 and bad[0].path.name == "latin.yaml" and bad[0].line is None


def test_list_pipelines_empty_project(tmp_path):
    assert list_pipelines(tmp_path) == ([], [])


def test_save_creates_dir_and_roundtrips(tmp_path):
    p = load_pipeline(FIXTURES / "jira-to-mr.yaml")
    out = save_pipeline(tmp_path, p, "jira-to-mr.yaml")
    assert out == tmp_path / ".claude/pipelines/jira-to-mr.yaml"
    assert load_pipeline(out) == p
    assert out.read_text().startswith("name: Jira to MR\ndefault: true\nagent: claude-code\nsteps:")


def test_save_uses_agent_dir_and_rejects_path_filenames(tmp_path):
    p = Pipeline(name="x", agent="codex", steps=[])
    assert save_pipeline(tmp_path, p, "a.yaml").parent == tmp_path / ".codex/pipelines"
    with pytest.raises(ValueError):
        save_pipeline(tmp_path, p, "../evil.yaml")


def test_unknown_key_reports_its_line(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text(doc(A, "  - id: g\n    name: G\n    type: gate\n    on_sendback: a\n"))
    with pytest.raises(PipelineError) as e:
        load_pipeline(f)
    assert e.value.line == 10 and "on_sendback" in e.value.message


def test_ids_with_dots_dashes_and_underscores_are_valid(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text(doc("  - id: Step_1.fetch-ticket\n    name: A\n    type: agent\n    prompt: p\n"))
    assert flat_steps(load_pipeline(f))[0].id == "Step_1.fetch-ticket"


def test_inputs_and_input_steps_load():
    p = load_pipeline(FIXTURES / "run-inputs.editor.yaml")
    assert [f.id for f in all_fields(p)] == ["jira", "links", "docs", "request", "depth"]
    depth = all_fields(p)[-1]
    assert depth.options[0] == FieldOption(label="Medium") and depth.options[1].description == "Fast, fewer findings"


def test_save_round_trips_inputs_and_fields(tmp_path):
    p = load_pipeline(FIXTURES / "run-inputs.editor.yaml")
    out = save_pipeline(tmp_path, p, "x.yaml")
    assert load_pipeline(out) == p
    assert "- Medium" in out.read_text(encoding="utf-8")


def test_save_without_inputs_is_unchanged(tmp_path):
    out = save_pipeline(tmp_path, load_pipeline(FIXTURES / "jira-to-mr.yaml"), "x.yaml")
    text = out.read_text(encoding="utf-8")
    assert "inputs:" not in text and "fields:" not in text



MODEL_STEP = "  - id: m\n    name: M\n    type: agent\n    model: opus\n    prompt: p\n"


def test_model_loads_and_round_trips(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text(doc(MODEL_STEP, A))
    p = load_pipeline(f)
    assert [s.model for s in flat_steps(p)] == ["opus", None]
    out = save_pipeline(tmp_path, p, "q.yaml").read_text()
    assert out.count("model:") == 1 and "model: opus" in out


@pytest.mark.parametrize("model", ["gpt-5.1-codex", "claude-opus-4-5", "claude-sonnet-4-5[1m]", "openai/gpt:5"])
def test_model_values_accepted(tmp_path, model):
    f = tmp_path / "p.yaml"
    f.write_text(doc(MODEL_STEP.replace("opus", model)))
    assert flat_steps(load_pipeline(f))[0].model == model


@pytest.mark.parametrize("yaml_text, msg", [
    (doc(MODEL_STEP.replace("opus", "'a b'")), "should match pattern"),
    (doc(MODEL_STEP.replace("opus", "'a&calc'")), "should match pattern"),
    (doc(MODEL_STEP.replace("opus", "'-x'")), "should match pattern"),
    (doc("  - id: g\n    name: G\n    type: gate\n    model: opus\n"), "only agent and action steps take a model"),
    (doc("  - id: c\n    name: C\n    type: check\n    run: x\n    model: opus\n"), "only agent and action steps take a model"),
    (doc("  - id: g\n    name: G\n    type: gate\n    effort: high\n"), "only agent and action steps take a model"),
    (doc("  - id: a\n    name: A\n    type: agent\n    prompt: x\n    effort: huge\n"), "effort"),
])
def test_model_rejected(tmp_path, yaml_text, msg):
    f = tmp_path / "p.yaml"
    f.write_text(yaml_text)
    with pytest.raises(PipelineError) as e:
        load_pipeline(f)
    assert msg in e.value.message


# ---- prompt_file, on_fail, output refs ----

from workbench.pipeline import handoff, render_outputs, rework_range, step_prompt  # noqa: E402

B = "  - id: b\n    name: B\n    type: agent\n    prompt: q\n"
G = "  - id: g\n    name: G\n    type: gate\n"
I = "  - id: i\n    name: I\n    type: input\n    fields:\n      - id: f\n        label: F\n        kind: text\n"


def check(extra=""):
    return "  - id: c\n    name: C\n    type: check\n    run: x\n" + extra


def proj_pipe(tmp_path, text):
    f = tmp_path / "proj" / ".claude" / "pipelines" / "p.yaml"
    f.parent.mkdir(parents=True)
    f.write_text(text)
    return f


def test_prompt_file_and_prompt_are_exclusive(tmp_path):
    f = proj_pipe(tmp_path, doc("  - id: a\n    name: A\n    type: agent\n    prompt: p\n    prompt_file: r.md\n"))
    (f.parent / "r.md").write_text("x")
    with pytest.raises(PipelineError) as e:
        load_pipeline(f)
    assert "prompt or prompt_file, not both" in e.value.message


def test_agent_needs_prompt_or_prompt_file(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text(doc("  - id: a\n    name: A\n    type: agent\n"))
    with pytest.raises(PipelineError) as e:
        load_pipeline(f)
    assert "needs prompt or prompt_file" in e.value.message


@pytest.mark.parametrize("rel, msg", [("../../../outside.md", "outside the project"), ("missing.md", "prompt_file not found")])
def test_prompt_file_must_exist_and_stay_inside_project(tmp_path, rel, msg):
    (tmp_path / "outside.md").write_text("x")
    f = proj_pipe(tmp_path, doc(f"  - id: a\n    name: A\n    type: agent\n    prompt_file: {rel}\n"))
    with pytest.raises(PipelineError) as e:
        load_pipeline(f)
    assert msg in e.value.message


def test_step_prompt_reads_file_live(tmp_path):
    f = proj_pipe(tmp_path, doc("  - id: a\n    name: A\n    type: agent\n    prompt_file: prompts/r.md\n"))
    (f.parent / "prompts").mkdir()
    (f.parent / "prompts" / "r.md").write_text("v1")
    s = flat_steps(load_pipeline(f))[0]
    assert step_prompt(s, f) == "v1"
    (f.parent / "prompts" / "r.md").write_text("v2")
    assert step_prompt(s, f) == "v2"
    assert step_prompt(flat_steps(load_pipeline(FIXTURES / "jira-to-mr.yaml"))[0], f).startswith("Fetch the Jira")


ON_FAIL_MSG = "on_fail of 'c' must point to an earlier agent or action step"


@pytest.mark.parametrize("yaml_text, msg", [
    (doc(check("    on_fail: b\n"), B), ON_FAIL_MSG),
    (doc(A, G, check("    on_fail: g\n")), ON_FAIL_MSG),
    (doc(A, I, check("    on_fail: i\n")), ON_FAIL_MSG),
    (doc(A, check("    on_fail: zz\n")), ON_FAIL_MSG),
    (doc(A, "  - parallel:\n" + "".join("  " + l + "\n" for l in (check("    on_fail: a\n") + B).splitlines())),
     "a check in a parallel group cannot use on_fail"),
    (doc(A, check("    max_attempts: 2\n")), "max_attempts needs on_fail"),
    (doc(A, check("    on_fail: a\n    max_attempts: 0\n")), "greater than or equal to 1"),
    (doc(A, check("    on_fail: a\n    max_attempts: 11\n")), "less than or equal to 10"),
    (doc(A, "  - id: b\n    name: B\n    type: agent\n    prompt: q\n    on_fail: a\n"), "only check steps take on_fail"),
    (doc("  - id: a\n    name: A\n    type: agent\n    prompt: '{{ b.output }}'\n", B),
     "a refers to b.output, which must be an earlier step"),
    (doc("  - parallel:\n" + "".join("  " + l + "\n" for l in (A + B.replace("prompt: q", "prompt: '{{a.output}}'")).splitlines())),
     "b refers to a.output, which must be an earlier step"),
    (doc(G, "  - id: a\n    name: A\n    type: agent\n    prompt: '{{ g.output }}'\n"), "g has no output"),
    (doc("  - id: a\n    name: A\n    type: agent\n    prompt: '{{ zz.output }}'\n"), "a refers to zz.output, but there is no step zz"),
])
def test_on_fail_and_output_ref_rules(tmp_path, yaml_text, msg):
    f = tmp_path / "p.yaml"
    f.write_text(yaml_text)
    with pytest.raises(PipelineError) as e:
        load_pipeline(f)
    assert msg in e.value.message


def test_on_fail_defaults_to_three_tries(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text(doc(A, check("    on_fail: a\n")))
    c = flat_steps(load_pipeline(f))[1]
    assert (c.on_fail, c.max_attempts) == ("a", None)


def test_output_refs_in_prompt_file_are_checked(tmp_path):
    f = proj_pipe(tmp_path, doc("  - id: a\n    name: A\n    type: agent\n    prompt_file: r.md\n"))
    (f.parent / "r.md").write_text("use {{ zz.output }}")
    with pytest.raises(PipelineError) as e:
        load_pipeline(f)
    assert "a refers to zz.output, but there is no step zz" in e.value.message


def test_render_outputs():
    assert render_outputs("x {{a.output}} y {{ b.output }}", {"a": "A"}) == ("x A y (b has no output)", ["b"])
    assert render_outputs("{{a.output}}", {"a": "{{a.output}}"}) == ("{{a.output}}", [])
    assert render_outputs("{{a.output}}", {"a": "long work\n## Handoff\nkeep this"}) == ("keep this", [])


def test_handoff():
    assert handoff("no heading") == "no heading"
    assert handoff("a\n### handoff:\nb\n## Handoff\nc") == "c"  # the last one wins
    assert handoff("a\n## Handoff\n  ") == "a\n## Handoff\n  "  # an empty section passes everything on
    assert handoff("see ## Handoff below") == "see ## Handoff below"  # only a heading line counts


def test_rework_range(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text(doc(A, "  - parallel:\n" + "".join("  " + l + "\n" for l in (B + B.replace("id: b", "id: b2")).splitlines()),
                     check(), G))
    p = load_pipeline(f)
    assert rework_range(p, "b2") == ["b", "b2", "c", "g"]
    assert rework_range(p, "a", "c") == ["a", "b", "b2", "c"]


def test_save_keeps_new_fields(tmp_path):
    f = proj_pipe(tmp_path, doc("  - id: a\n    name: A\n    type: agent\n    prompt_file: r.md\n",
                                check("    on_fail: a\n    max_attempts: 5\n")))
    (f.parent / "r.md").write_text("x")
    out = save_pipeline(tmp_path / "proj", load_pipeline(f), "q.yaml")
    a, c = flat_steps(load_pipeline(out))
    assert (a.prompt_file, a.prompt, c.on_fail, c.max_attempts) == ("r.md", None, "a", 5)


def test_is_referenced(tmp_path):
    from workbench.pipeline import is_referenced
    f = proj_pipe(tmp_path, doc("  - id: a\n    name: A\n    type: agent\n    prompt: go\n"
                                "  - id: b\n    name: B\n    type: agent\n    prompt_file: r.md\n"))
    (f.parent / "r.md").write_text("use {{ a.output }}")
    p = load_pipeline(f)
    assert is_referenced(p, "a", f) and not is_referenced(p, "b", f)
