import asyncio
from pathlib import Path

import pytest

from workbench.pipeline import PipelineError, parse_pipeline_text


def test_when_only_on_agent_and_action_steps():
    p = parse_pipeline_text("name: x\nsteps:\n- {id: a, name: A, type: agent, prompt: p, when: 'true'}\n", Path("x.yaml"))
    assert p.steps[0].when == "true"
    with pytest.raises(PipelineError):
        parse_pipeline_text("name: x\nsteps:\n- {id: c, name: C, type: check, run: 'true', when: 'true'}\n", Path("x.yaml"))


def test_when_ask_may_name_an_earlier_output_but_not_with_when():
    head = "name: x\nsteps:\n- {id: a, name: A, type: agent, prompt: p}\n"
    ok = parse_pipeline_text(head + "- {id: b, name: B, type: agent, prompt: p, when_ask: 'UI? {{ a.output }}'}\n", Path("x.yaml"))
    assert ok.steps[1].when_ask
    for bad in ("when_ask: 'UI? {{ nope.output }}'", "when_ask: q, when: 'true'"):
        with pytest.raises(PipelineError):
            parse_pipeline_text(head + "- {id: b, name: B, type: agent, prompt: p, " + bad + "}\n", Path("x.yaml"))


def test_a_skipped_step_starts_no_session_and_the_run_goes_on():
    graph = pytest.importorskip("workbench.engine.graph")
    from langgraph.checkpoint.memory import MemorySaver

    p = parse_pipeline_text("name: x\nsteps:\n- {id: a, name: A, type: agent, prompt: p, when_ask: q}\n"
                            "- {id: b, name: B, type: agent, prompt: p}\n", Path("x.yaml"))
    ran = []

    class Steps:
        async def wanted(self, s, state):
            return False

        async def agent(self, s, state):
            ran.append(s.id)
            return {}

    g = graph.compile_pipeline(p, Steps(), MemorySaver())
    from workbench.engine.state import initial_state
    out = asyncio.run(g.ainvoke(initial_state(1), graph.config_for(1)))
    assert ran == ["b"] and out["status"] == {"a": "skipped", "b": "done"}


def test_only_the_step_a_handoff_takes_from_is_asked_for_a_summary():
    from workbench.pipeline import is_referenced
    p = parse_pipeline_text("name: x\nsteps:\n- {id: a, name: A, type: agent, prompt: p}\n"
                            "- {id: b, name: B, type: agent, prompt: p}\n"
                            "- {id: c, name: C, type: agent, prompt: p, session: handoff}\n", Path("x.yaml"))
    assert is_referenced(p, "b", Path("x.yaml")) and not is_referenced(p, "a", Path("x.yaml"))
