from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from workbench.engine import compile_pipeline, config_for, initial_state
from workbench.pipeline import Pipeline, flat_steps, load_pipeline

FIXTURE = Path(__file__).parent / "fixtures" / "jira-to-mr.yaml"


class Rec:
    """In-memory StepRunner: records every call, and the note each agent call saw."""

    def __init__(self, checks=None):
        self.calls: list[str] = []
        self.notes: list[tuple[str, str | None]] = []
        self.checks = checks or {}  # step id -> list of results, consumed in order

    async def agent(self, step, state):
        self.calls.append(step.id)
        self.notes.append((step.id, state["note"]))
        return {"sessions": {step.id: f"s-{step.id}"}}

    async def check(self, step, state):
        self.calls.append(step.id)
        results = self.checks.get(step.id)
        ok = results.pop(0) if results else True
        return (0 if ok else 1), ""


def small(*steps) -> Pipeline:
    return Pipeline.model_validate({"name": "x", "steps": list(steps)})


A = {"id": "a", "name": "A", "type": "agent", "prompt": "p"}
C = {"id": "c", "name": "C", "type": "check", "run": "true"}
M = {"id": "m", "name": "M", "type": "action", "prompt": "p"}


async def start(p, rec, run_id=1):
    g = compile_pipeline(p, rec, InMemorySaver())
    return g, await g.ainvoke(initial_state(run_id), config_for(run_id))


async def resume(g, value, run_id=1):
    return await g.ainvoke(Command(resume=value), config_for(run_id))


async def test_linear_run_completes_in_order():
    rec = Rec()
    _, out = await start(small(A, C, M), rec)
    assert "__interrupt__" not in out
    assert rec.calls == ["a", "c", "m"]
    assert out["status"] == {"a": "done", "c": "done", "m": "done"}
    assert out["sessions"] == {"a": "s-a", "m": "s-m"}


async def test_gate_interrupts_then_approve_continues():
    rec = Rec()
    g, out = await start(load_pipeline(FIXTURE), rec)
    assert out["__interrupt__"][0].value == {"kind": "gate", "step": "doc-review"}
    assert rec.calls == ["fetch-ticket"]
    out = await resume(g, {"decision": "approve"})
    assert out["__interrupt__"][0].value["step"] == "spec-review"
    assert out["status"]["doc-review"] == "done"
    # resuming the gate did not re-run the agent before it
    assert rec.calls == ["fetch-ticket", "write-spec", "impact-scan"]


async def test_send_back_reruns_target_and_following_steps():
    rec = Rec()
    g, _ = await start(load_pipeline(FIXTURE), rec)
    await resume(g, {"decision": "approve"})
    out = await resume(g, {"decision": "approve"})
    assert out["__interrupt__"][0].value["step"] == "sign-off"
    before = list(rec.calls)

    out = await resume(g, {"decision": "send_back", "note": "cover the null case"})
    # R4: target is in a parallel group, so the whole group reruns, then everything after it
    assert out["__interrupt__"][0].value["step"] == "sign-off"
    rerun = rec.calls[len(before):]
    assert sorted(rerun[:2]) == ["implement", "write-tests"]
    assert rerun[2:] == ["run-tests", "code-review"]
    assert out["rework"] == 1 and out["note"] == "cover the null case"
    assert ("implement", "cover the null case") in rec.notes
    assert out["status"]["sign-off"] == "wait" and out["status"]["open-mr"] == "wait"
    assert out["status"]["spec-review"] == "done"

    out = await resume(g, {"decision": "approve"})
    assert "__interrupt__" not in out
    assert all(v == "done" for v in out["status"].values())
    assert {s: rec.calls.count(s) for s in ("fetch-ticket", "implement", "write-tests", "open-mr")} == {
        "fetch-ticket": 1, "implement": 2, "write-tests": 2, "open-mr": 1,
    }


async def test_send_back_to_linear_step_resets_it_and_after():
    rec = Rec()
    g, _ = await start(load_pipeline(FIXTURE), rec)
    out = await resume(g, {"decision": "send_back", "note": "wrong ticket"})
    assert out["__interrupt__"][0].value["step"] == "doc-review"
    assert rec.calls == ["fetch-ticket", "fetch-ticket"]
    assert rec.notes[-1] == ("fetch-ticket", "wrong ticket")
    assert out["status"] == {"fetch-ticket": "done", "doc-review": "wait"} | {
        s.id: "wait" for s in flat_steps(load_pipeline(FIXTURE))[2:]
    }


async def test_parallel_steps_both_run_before_join():
    rec = Rec()
    g, _ = await start(load_pipeline(FIXTURE), rec)
    await resume(g, {"decision": "approve"})
    await resume(g, {"decision": "approve"})
    i = rec.calls.index("run-tests")
    assert {"implement", "write-tests"} <= set(rec.calls[:i])
    assert rec.calls.count("run-tests") == 1


async def test_failed_check_waits_then_retry():
    rec = Rec(checks={"c": [False, True]})
    g, out = await start(small(A, C, M), rec)
    assert out["__interrupt__"][0].value == {"kind": "check_failed", "step": "c"}
    assert out["status"]["c"] == "failed" and "m" not in out["status"]
    out = await resume(g, "retry")
    assert "__interrupt__" not in out
    assert rec.calls == ["a", "c", "c", "m"]
    assert out["status"] == {"a": "done", "c": "done", "m": "done"}


async def test_failed_check_stop_ends_run():
    rec = Rec(checks={"c": [False]})
    g, _ = await start(small(A, C, M), rec)
    out = await resume(g, "stop")
    assert "__interrupt__" not in out
    assert rec.calls == ["a", "c"]
    assert out["status"] == {"a": "done", "c": "failed"}


async def test_failed_check_in_parallel_holds_the_join():
    rec = Rec(checks={"c": [False, True]})
    g, out = await start(small({"parallel": [A, C]}, M), rec)
    assert out["__interrupt__"][0].value == {"kind": "check_failed", "step": "c"}
    assert "m" not in rec.calls
    out = await resume(g, "retry")
    assert "__interrupt__" not in out
    assert rec.calls.count("m") == 1 and rec.calls.count("a") == 1
    assert out["status"] == {"a": "done", "c": "done", "m": "done"}


async def test_state_has_no_transcript_text():
    rec = Rec()
    g, _ = await start(load_pipeline(FIXTURE), rec)
    await resume(g, {"decision": "approve"})
    await resume(g, {"decision": "approve"})
    out = await resume(g, {"decision": "approve"})
    assert "__interrupt__" not in out
    assert set(out) == {"run_id", "status", "sessions", "rework", "note", "values"}
    for v in out.values():
        assert v is None or isinstance(v, (int, str)) or (
            isinstance(v, dict) and all(isinstance(k, str) and isinstance(x, str) for k, x in v.items())
        )


async def test_approve_after_send_back_clears_the_note():
    rec = Rec()
    g, _ = await start(load_pipeline(FIXTURE), rec)
    out = await resume(g, {"decision": "send_back", "note": "wrong ticket"})
    assert out["note"] == "wrong ticket"
    out = await resume(g, {"decision": "approve"})
    assert out["note"] is None
    assert ("write-spec", None) in rec.notes


I = {"id": "i", "name": "I", "type": "input", "fields": [{"id": "depth", "label": "Review depth", "kind": "text"}]}
B = {"id": "b", "name": "B", "type": "agent", "prompt": "p"}


async def test_input_step_interrupts_and_submit_merges_values():
    rec = Rec()
    g, out = await start(small(A, I, B), rec)
    assert out["__interrupt__"][0].value == {"kind": "input", "step": "i", "values": {}}
    assert rec.calls == ["a"]
    out = await resume(g, {"decision": "submit", "values": {"depth": "Low"}})
    assert "__interrupt__" not in out
    assert out["values"] == {"depth": "Low"} and out["status"]["i"] == "done"
    assert rec.calls == ["a", "b"]


async def test_input_step_refuses_a_bad_answer():
    import pytest
    g, _ = await start(small(A, I, B), Rec())
    with pytest.raises(ValueError):
        await resume(g, "submit")


async def test_send_back_onto_input_step_prefills_previous_answer():
    G = {"id": "g", "name": "G", "type": "gate", "on_send_back": "i"}
    g, _ = await start(small(A, I, G), Rec())
    out = await resume(g, {"decision": "submit", "values": {"depth": "Low"}})
    assert out["__interrupt__"][0].value["step"] == "g"
    out = await resume(g, {"decision": "send_back", "note": "deeper"})
    assert out["__interrupt__"][0].value == {"kind": "input", "step": "i", "values": {"depth": "Low"}}
