"""Compile a Pipeline into a LangGraph StateGraph. Node names are step ids."""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from workbench.engine.state import RunState, StepRunner
from workbench.pipeline import Pipeline, Step, flat_steps, groups as groups_of, rework_range, DEFAULT_TRIES


def config_for(run_id: int) -> dict:
    return {"configurable": {"thread_id": str(run_id)}}


def compile_pipeline(p: Pipeline, steps: StepRunner, checkpointer, start: str | None = None, end: str | None = None,
                     away: list[list[Step]] | None = None):
    """start: a re-run's first step; the graph begins at its whole group (the steps before it were carried).
    end: the last step a teammate's handed run does; the graph ends after its group.
    away: blocks of steps a teammate does (handoff.py): the first one hands them all on, the rest pass through."""
    groups = groups_of(p)
    if end is not None:
        groups = groups[:next(k for k, grp in enumerate(groups) if any(s.id == end for s in grp)) + 1]
    order = flat_steps(p)
    by_id = {s.id: s for s in order}
    group_of = {s.id: grp for grp in groups for s in grp}
    heads = [[s.id for s in grp] for grp in groups] + [[END]]
    block_of = {s.id: b for b in away or [] for s in b}

    def handoff_node(block: list[Step]):
        async def run(state: RunState):
            return await steps.handoff(block, state)
        return run

    send_back_targets = {g.on_send_back for g in flat_steps(p) if g.on_send_back}

    def agent_node(s: Step):
        async def run(state: RunState):
            sent = state.get("fixing") == s.id or (state.get("note") and s.id in send_back_targets)
            if (s.when or s.when_ask) and not sent and not await steps.wanted(s, state):
                return {"status": {s.id: "skipped"}}
            update = await steps.agent(s, state)
            return {**update, "status": {**update.get("status", {}), s.id: "done"}}
        return run

    def tries_left(s: Step, state: RunState) -> bool:
        return bool(s.on_fail) and (state.get("tries") or {}).get(s.id, 0) < (s.max_attempts or DEFAULT_TRIES)

    def check_node(s: Step):
        async def run(state: RunState):
            code, _ = await steps.check(s, state)
            if code == 0:
                return {"status": {s.id: "done"}, **({"fixing": None, "fix_from": None} if s.on_fail else {})}
            update: dict = {"status": {s.id: "failed"}}
            if s.on_fail:
                n = (state.get("tries") or {}).get(s.id, 0) + 1
                update["tries"] = {s.id: n}
                if n < (s.max_attempts or DEFAULT_TRIES):
                    update.update(fixing=s.on_fail, fix_from=s.id, fix_code=code)
            return update
        return run

    def check_fix_node(s: Step):
        # the check failed with tries left: its output goes back to the on_fail step, which runs again
        async def run(state: RunState):
            ids = rework_range(p, s.on_fail, s.id)
            await steps.sent_to_fix(s, state, s.on_fail, state["tries"][s.id], ids)
            return Command(update={"status": {x: "wait" for x in ids}}, goto=[x.id for x in group_of[s.on_fail]])
        return run

    def check_failed_node(s: Step):
        # Separate node so the failed status is checkpointed and the check is not re-run
        # when LangGraph re-executes this node on resume.
        async def run(state: RunState):
            answer = interrupt({"kind": "check_failed", "step": s.id})
            if answer == "retry":  # the fix loop gets its full count of tries again
                return Command(update={"tries": {s.id: 0}} if s.on_fail else {}, goto=s.id)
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
                return Command(
                    update={
                        "rework": state["rework"] + 1,
                        "note": answer.get("note"),
                        "status": {x: "wait" for x in rework_range(p, s.on_send_back)},
                    },
                    goto=[x.id for x in group_of[s.on_send_back]],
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
    first = next((k for k, grp in enumerate(groups) if start is None or any(s.id == start for s in grp)), None)
    if first is None:  # a re-run whose start step was removed from the pipeline since
        raise ValueError(f"Step {start} is not in the pipeline any more.")
    for h in heads[first]:
        g.add_edge(START, h)
    for k, grp in enumerate(groups):
        nxt = heads[k + 1]
        exits = []
        for s in grp:
            if s.id in block_of:  # a teammate's: one node hands the block on, the others are already done
                b = block_of[s.id]
                g.add_node(s.id, handoff_node(b) if s is b[0] else (lambda state: {}))
                if len(grp) == 1:
                    for h in nxt:
                        g.add_edge(s.id, h)
                else:
                    exits.append(s.id)
                continue
            if s.type in ("gate", "input"):  # no edges of their own: Command.goto
                g.add_node(s.id, (gate_node if s.type == "gate" else input_node)(s, nxt))
                continue
            if s.type == "check":
                g.add_node(s.id, check_node(s))
                g.add_node(f"{s.id}__failed", check_failed_node(s))
                if s.on_fail:
                    g.add_node(f"{s.id}__fix", check_fix_node(s))
                # in a group the join barrier needs a node of its own to wait on
                ok = nxt if len(grp) == 1 else [f"{s.id}__ok"]
                if len(grp) > 1:
                    g.add_node(ok[0], lambda state: {})
                    exits.append(ok[0])
                g.add_conditional_edges(
                    s.id,
                    lambda state, s=s, ok=ok: ok if state["status"][s.id] == "done"
                    else f"{s.id}__fix" if tries_left(s, state) else f"{s.id}__failed",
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
