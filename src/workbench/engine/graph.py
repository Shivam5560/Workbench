"""Compile a Pipeline into a LangGraph StateGraph. Node names are step ids."""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from workbench.engine.state import RunState, StepRunner
from workbench.pipeline import Pipeline, Step, flat_steps, groups as groups_of


def config_for(run_id: int) -> dict:
    return {"configurable": {"thread_id": str(run_id)}}


def compile_pipeline(p: Pipeline, steps: StepRunner, checkpointer):
    groups = groups_of(p)
    order = flat_steps(p)
    by_id = {s.id: s for s in order}
    group_of = {s.id: grp for grp in groups for s in grp}
    heads = [[s.id for s in grp] for grp in groups] + [[END]]

    def agent_node(s: Step):
        async def run(state: RunState):
            update = await steps.agent(s, state)
            return {**update, "status": {**update.get("status", {}), s.id: "done"}}
        return run

    def check_node(s: Step):
        async def run(state: RunState):
            ok = await steps.check(s, state)
            return {"status": {s.id: "done" if ok else "failed"}}
        return run

    def check_failed_node(s: Step):
        # Separate node so the failed status is checkpointed and the check is not re-run
        # when LangGraph re-executes this node on resume.
        async def run(state: RunState):
            answer = interrupt({"kind": "check_failed", "step": s.id})
            if answer == "retry":
                return Command(goto=s.id)
            if answer == "stop":
                return Command(goto=END)
            raise ValueError(f"check {s.id!r}: resume must be 'retry' or 'stop', got {answer!r}")
        return run

    def gate_node(s: Step, nxt: list[str]):
        async def run(state: RunState):
            answer = interrupt({"kind": "gate", "step": s.id})
            decision = answer.get("decision") if isinstance(answer, dict) else None
            if decision == "approve":
                return Command(update={"status": {s.id: "done"}, "note": None}, goto=nxt)
            if decision == "send_back" and s.on_send_back:
                # R4: a target inside a parallel group sends back to every branch, or the join never fires
                back = group_of[s.on_send_back]
                start = order.index(back[0])
                return Command(
                    update={
                        "rework": state["rework"] + 1,
                        "note": answer.get("note"),
                        "status": {x.id: "wait" for x in order[start:]},
                    },
                    goto=[x.id for x in back],
                )
            raise ValueError(f"gate {s.id!r}: bad decision {answer!r}")
        return run

    def input_node(s: Step, nxt: list[str]):
        async def run(state: RunState):
            vals = state.get("values") or {}
            answer = interrupt({"kind": "input", "step": s.id,
                                "values": {f.id: vals[f.id] for f in s.fields if vals.get(f.id) is not None}})
            if isinstance(answer, dict) and answer.get("decision") == "submit":
                return Command(update={"values": answer.get("values") or {}, "status": {s.id: "done"}}, goto=nxt)
            raise ValueError(f"input {s.id!r}: bad answer {answer!r}")
        return run

    g = StateGraph(RunState)
    joins: list[tuple[list[str], str]] = []  # added last: a join edge needs its target node to exist
    for h in heads[0]:
        g.add_edge(START, h)
    for k, grp in enumerate(groups):
        nxt = heads[k + 1]
        exits = []
        for s in grp:
            if s.type in ("gate", "input"):  # no edges of their own: Command.goto
                g.add_node(s.id, (gate_node if s.type == "gate" else input_node)(s, nxt))
                continue
            if s.type == "check":
                g.add_node(s.id, check_node(s))
                g.add_node(f"{s.id}__failed", check_failed_node(s))
                # in a group the join barrier needs a node of its own to wait on
                ok = nxt if len(grp) == 1 else [f"{s.id}__ok"]
                if len(grp) > 1:
                    g.add_node(ok[0], lambda state: {})
                    exits.append(ok[0])
                g.add_conditional_edges(
                    s.id,
                    lambda state, s=s, ok=ok: ok if state["status"][s.id] == "done" else f"{s.id}__failed",
                )
                continue
            g.add_node(s.id, agent_node(s))
            if len(grp) == 1:
                for h in nxt:
                    g.add_edge(s.id, h)
            else:
                exits.append(s.id)
        joins += [(exits, h) for h in nxt if exits]
    for exits, h in joins:
        g.add_edge(exits, h)
    return g.compile(checkpointer=checkpointer)
