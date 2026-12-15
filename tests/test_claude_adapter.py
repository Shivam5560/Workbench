import shutil

import pytest
from types import SimpleNamespace as NS

from workbench.linked import LinkedFolder
from workbench.providers.base import FolderAsk, PermissionAsk, StepRequest
from workbench.providers.claude import make_can_use_tool, result_to_step, to_events
from claude_agent_sdk import AssistantMessage, ResultMessage, SystemMessage, TextBlock, ThinkingBlock, ToolUseBlock


def assistant(*blocks):
    return AssistantMessage(content=list(blocks), model="m")


def tool_use(name, inp):
    return ToolUseBlock(id="t1", name=name, input=inp)


def result(**kw):
    base = dict(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1,
                session_id="s1", total_cost_usd=0.5, usage={"input_tokens": 10, "output_tokens": 5})
    return ResultMessage(**{**base, **kw})


def ctx():
    return NS(signal=None, suggestions=[])


def test_tool_use_maps_to_tool_event():
    [e] = to_events(assistant(tool_use("Edit", {"file_path": "pricing/QuoteService.java", "old_string": "a\nb", "new_string": "a\nb\nc"})))
    assert e.kind == "tool" and e.data["verb"] == "Edited"
    assert e.data["target"] == "pricing/QuoteService.java" and e.data["diff"] == [1, 0]


def test_tool_event_carries_trimmed_input():
    [e] = to_events(assistant(tool_use("Write", {"file_path": "a", "content": "x" * 5000})))
    assert e.data["input"]["file_path"] == "a" and len(e.data["input"]["content"]) == 4000


def test_tool_verbs_and_targets():
    cases = [("Read", {"file_path": "a"}, "Read", "a"), ("Write", {"file_path": "b"}, "Created", "b"),
             ("Grep", {"pattern": "x"}, "Searched for", "x"), ("Bash", {"command": "ls"}, "Ran", "ls"),
             ("WebFetch", {"url": "u"}, "WebFetch", "")]
    for name, inp, verb, target in cases:
        [e] = to_events(assistant(tool_use(name, inp)))
        assert (e.data["verb"], e.data["target"]) == (verb, target)


def test_text_and_thinking_map():
    evs = to_events(assistant(TextBlock(text="hi"), ThinkingBlock(thinking="hmm", signature="s")))
    assert [(e.kind, e.data) for e in evs] == [("text", {"text": "hi", "model": "m"}), ("thinking", {"text": "hmm", "model": "m"})]


def test_init_system_message_maps_to_session():
    [e] = to_events(SystemMessage(subtype="init", data={"session_id": "abc"}))
    assert e.kind == "session" and e.data == {"session_id": "abc"}
    assert to_events(SystemMessage(subtype="other", data={})) == []


def test_result_message_maps_to_step_result():
    r = result_to_step(result(), "last words")
    assert (r.ok, r.session_id, r.cost_usd, r.tokens, r.summary, r.error) == (True, "s1", 0.5, 15, "last words", None)
    r = result_to_step(result(is_error=True, subtype="error_max_turns", total_cost_usd=None, usage=None), "x" * 600)
    assert not r.ok and r.cost_usd == 0 and r.tokens == 0 and len(r.summary) > 500 and r.error == "error_max_turns"


BLOCKED = 'UserPromptSubmit operation blocked by hook:\n[node gov.mjs prompt]: Required plugins missing: x@y.'


def test_prompt_blocked_by_a_hook_fails_the_step():
    # live 2026-11-30: a UserPromptSubmit block ends the session as subtype "success" with no turns
    r = result_to_step(result(num_turns=0, total_cost_usd=0, usage=None, result=BLOCKED), "")
    assert not r.ok and r.error == BLOCKED


def test_usage_limit_shows_its_message_not_the_subtype():
    # live 2026-11-30: a usage limit ends as is_error=True, subtype "success", message in .result
    limit = "You've hit your 5-hour limit · resets 11:10pm (Asia/Calcutta)"
    r = result_to_step(result(is_error=True, subtype="success", num_turns=1, result=limit), "")
    assert not r.ok and r.error == limit


def test_informational_system_message_shows_in_the_feed():
    [e] = to_events(SystemMessage(subtype="informational", data={"content": BLOCKED}))
    assert e.kind == "text" and e.data == {"text": BLOCKED}


async def test_secret_path_denied_without_ask():
    called = False

    async def ask(a):
        nonlocal called
        called = True
        return "allow_once"

    cb = make_can_use_tool("impl", ask)
    for tool, inp in [("Read", {"file_path": "config/.env"}), ("Grep", {"pattern": "*.pem"}),
                      ("Bash", {"command": "cat .env"}), ("NotebookEdit", {"notebook_path": "id_rsa"})]:
        r = await cb(tool, inp, ctx())
        assert r.behavior == "deny" and r.message == "Secrets are off limits in Workbench."
    assert not called


async def test_ask_decisions_map_and_carry_rule():
    seen: list[PermissionAsk] = []

    def ask_with(decision):
        async def ask(a):
            seen.append(a)
            return decision
        return ask

    inp = {"command": "mvn -q test"}
    assert (await make_can_use_tool("tests", ask_with("always"))("Bash", inp, ctx())).behavior == "allow"
    assert (await make_can_use_tool("tests", ask_with("allow_once"))("Bash", inp, ctx())).behavior == "allow"
    d = await make_can_use_tool("tests", ask_with("deny"))("Bash", inp, ctx())
    assert d.behavior == "deny" and "declined" in d.message
    assert seen[0].rule == "Bash(mvn *)" and seen[0].step_id == "tests" and seen[0].tool == "Bash"


def test_available_reports_missing_cli(monkeypatch):
    from workbench.providers import claude
    monkeypatch.setattr(claude, "_find_cli", lambda: (_ for _ in ()).throw(claude.CLINotFoundError("nope")))
    ok, why = claude.ClaudeCodeProvider().available()
    assert not ok and "nope" in why


async def test_steer_keeps_step_streaming_and_cancel_reports_cancelled(monkeypatch):
    from workbench.providers import claude
    import asyncio

    class Client:
        def __init__(self, *a, **k):
            self.turns, self.queries = [], []

        async def connect(self): ...
        async def disconnect(self): ...
        async def query(self, p): self.queries.append(p)
        async def interrupt(self): self.turns.append("int")

        async def receive_response(self):
            if "int" in self.turns and len(self.queries) > 1:  # post-steer turn
                yield assistant(TextBlock(text="done after steer"))
                yield result()
            elif self.turns:  # interrupted turn ends with its own result
                self.turns.append("seen")
                yield result(is_error=True, subtype="error_during_execution")
                self.turns.append("seen")
            else:
                await asyncio.sleep(0.05)
                yield result(is_error=True, subtype="error_during_execution")

    monkeypatch.setattr(claude, "ClaudeSDKClient", Client)
    p, evs = claude.ClaudeCodeProvider(), []

    async def on_event(e): evs.append(e)
    async def ask(a): return "deny"

    from pathlib import Path
    from workbench.providers.base import StepRequest
    t = asyncio.create_task(p.run_step(StepRequest(1, "s", "go", Path("."), [], None, None), on_event, ask))
    await asyncio.sleep(0.01)
    await p.steer(1, "s", "use tabs")
    r = await t
    assert r.ok and r.summary == "done after steer"


def pre_tool(tool, inp):
    return {"hook_event_name": "PreToolUse", "session_id": "s", "transcript_path": "t", "cwd": ".",
            "tool_name": tool, "tool_input": inp, "tool_use_id": "t1"}


async def test_secret_hook_denies_secret_paths_and_allows_others():
    from workbench.providers.claude import SECRET_MSG, deny_secrets
    for tool, inp in [("Read", {"file_path": "config/.env"}), ("Bash", {"command": "cat .env"}),
                      ("Bash", {"command": 'cat "config/.env"'}), ("Grep", {"pattern": "x", "glob": "*.pem"})]:
        out = await deny_secrets(pre_tool(tool, inp), "t1", {"signal": None})
        assert out["hookSpecificOutput"] == {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": SECRET_MSG}, (tool, inp)
    for tool, inp in [("Read", {"file_path": "src/app.py"}), ("Bash", {"command": "mvn -q test"}),
                      ("Grep", {"pattern": "TODO", "glob": "*.java"})]:
        assert await deny_secrets(pre_tool(tool, inp), "t1", {"signal": None}) == {}, (tool, inp)


async def test_secret_hook_is_on_every_client(monkeypatch):
    """run_step and follow_up both carry the PreToolUse hook; settings allow rules cannot shadow it."""
    from pathlib import Path
    from workbench.providers import claude
    from workbench.providers.base import StepRequest
    seen = []

    class Client:
        def __init__(self, options): seen.append(options)
        async def connect(self): ...
        async def disconnect(self): ...
        async def query(self, p): ...
        async def receive_response(self):
            yield result()

    monkeypatch.setattr(claude, "ClaudeSDKClient", Client)
    p = claude.ClaudeCodeProvider()

    async def on_event(e): ...
    async def ask(a): return "deny"
    await p.run_step(StepRequest(1, "s", "go", Path("."), [], None, None), on_event, ask)
    await p.follow_up("sess", Path("."), "why?", on_event)
    assert len(seen) == 2
    for o in seen:
        [m] = o.hooks["PreToolUse"]
        assert m.on_failure == "block"
    assert [[h.__qualname__ for h in m.hooks] for [m] in (o.hooks["PreToolUse"] for o in seen)] == [
        ["deny_secrets", "shrink_images.<locals>.hook", "ask_questions"],
        ["deny_secrets", "shrink_images.<locals>.hook"]]  # only a step can ask a question
    assert seen[0].can_use_tool is not None


def test_tool_meta_is_a_string_or_none():
    [e] = to_events(assistant(tool_use("Read", {"file_path": "a"})))
    assert e.data["meta"] is None


@pytest.mark.parametrize("tool,inp", [
    ("Grep", {"pattern": "x", "glob": ".env*"}), ("Glob", {"pattern": "**/*.p?m"}),
    ("Bash", {"command": "cat .e*"}), ("Bash", {"command": "cat .en''v"}), ("Bash", {"command": 'cat "$(ls .env*)"'})])
async def test_secret_globs_and_quotes_denied(tool, inp):
    from workbench.providers.claude import deny_secrets
    out = await deny_secrets(pre_tool(tool, inp), "t1", {"signal": None})
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


async def test_plain_globs_still_run():
    from workbench.providers.claude import deny_secrets
    for tool, inp in [("Bash", {"command": "ls *"}), ("Glob", {"pattern": "src/**/*.ts"})]:
        assert await deny_secrets(pre_tool(tool, inp), "t1", {"signal": None}) == {}


def guard(tmp_path, access):
    from workbench.providers.claude import FolderGuard
    proj, fe = tmp_path / "p", tmp_path / "fe"
    proj.mkdir(exist_ok=True)
    fe.mkdir(exist_ok=True)
    return FolderGuard(proj, [LinkedFolder(fe.resolve(), "../fe", access, "Added by you")])


def decision(out):
    return out.get("hookSpecificOutput", {}).get("permissionDecision")


READ_FE = ("Read", {"file_path": "../fe/a.ts"})
EDIT_FE = ("Edit", {"file_path": "../fe/a.ts", "old_string": "a", "new_string": "b"})
BASH_FE = ("Bash", {"command": "ls ../fe"})


async def test_folder_hook_by_access_level(tmp_path):
    cases = {"never": ["deny", "deny", "deny"], "read": [None, "deny", "ask"],
             "rw": [None, None, None], "ask": ["ask", "ask", "ask"]}
    for access, want in cases.items():
        g = guard(tmp_path, access)
        for (tool, inp), d in zip([READ_FE, EDIT_FE, BASH_FE], want):
            assert decision(await g.hook(pre_tool(tool, inp), "t1", {"signal": None})) == d, (access, tool)
        assert await g.hook(pre_tool("Read", {"file_path": "src/a.py"}), "t1", {"signal": None}) == {}
    out = await guard(tmp_path, "read").hook(pre_tool(*EDIT_FE), "t1", {"signal": None})
    assert out["hookSpecificOutput"]["permissionDecisionReason"] == "../fe is read only for this project."


async def test_folder_ask_once_then_reads_pass_and_writes_ask_again(tmp_path):
    g, asked = guard(tmp_path, "ask"), []

    async def ask(a):
        asked.append(a)
        return "allow_once"

    cb = make_can_use_tool("impl", ask, g)
    r = await cb(*READ_FE, ctx())
    assert r.behavior == "allow" and r.updated_permissions[0].type == "addDirectories"
    assert r.updated_permissions[0].directories == [str((tmp_path / "fe").resolve())]
    [a] = asked
    assert isinstance(a, FolderAsk) and (a.step_id, a.folder.shown, a.write, a.tool) == ("impl", "../fe", False, "Read")
    assert decision(await g.hook(pre_tool("Read", {"file_path": "../fe/b.ts"}), "t1", {})) is None
    assert decision(await g.hook(pre_tool("Write", {"file_path": "../fe/b.ts", "content": "x"}), "t1", {})) == "ask"
    r = await cb("Write", {"file_path": "../fe/b.ts", "content": "x"}, ctx())
    assert r.behavior == "allow" and asked[-1].write is True and g.level[(tmp_path / "fe").resolve()] == "rw"


async def test_folder_denied_and_bash_still_gets_command_card(tmp_path):
    async def deny(a):
        return "deny"

    r = await make_can_use_tool("impl", deny, guard(tmp_path, "ask"))(*READ_FE, ctx())
    assert r.behavior == "deny" and r.message == "The person running this pipeline did not allow ../fe."
    asked = []

    async def allow(a):
        asked.append(a)
        return "allow_once"

    r = await make_can_use_tool("impl", allow, guard(tmp_path, "ask"))("Bash", {"command": "touch ../fe/x"}, ctx())
    assert r.behavior == "allow" and [type(a).__name__ for a in asked] == ["FolderAsk", "PermissionAsk"]
    asked.clear()  # a command that only reads asks for the folder, not for the command
    r = await make_can_use_tool("impl", allow, guard(tmp_path, "ask"))(*BASH_FE, ctx())
    assert r.behavior == "allow" and [type(a).__name__ for a in asked] == ["FolderAsk"]


async def test_blocked_path_from_the_cli_counts(tmp_path):
    g = guard(tmp_path, "never")
    r = await make_can_use_tool("impl", None, g)(
        "Bash", {"command": "cat x"}, NS(signal=None, suggestions=[], blocked_path=str(tmp_path / "fe" / "x")))
    assert r.behavior == "deny" and r.message == "../fe is off limits for this project."


async def test_run_step_adds_allowed_folders_and_the_folder_hook(monkeypatch, tmp_path):
    from workbench.providers import claude
    seen = []

    class Client:
        def __init__(self, options): seen.append(options)
        async def connect(self): ...
        async def disconnect(self): ...
        async def query(self, p): ...
        async def receive_response(self):
            yield result()

    monkeypatch.setattr(claude, "ClaudeSDKClient", Client)
    fe, other = (tmp_path / "fe").resolve(), (tmp_path / "other").resolve()
    fe.mkdir()
    folders = [LinkedFolder(fe, "../fe", "read", "x"), LinkedFolder(other, "../other", "ask", "x"),
               LinkedFolder((tmp_path / "gone").resolve(), "../gone", "rw", "x")]  # M7: missing, so not added

    async def on_event(e): ...
    async def ask(a): return "deny"
    await claude.ClaudeCodeProvider().run_step(StepRequest(1, "s", "go", tmp_path, folders, None, None), on_event, ask)
    [o] = seen
    assert o.add_dirs == [fe]
    [m] = o.hooks["PreToolUse"]
    assert m.hooks[0] is claude.deny_secrets and len(m.hooks) == 4 and m.on_failure == "block"


async def test_strictest_folder_wins_for_one_command(tmp_path):
    """I2: a command touching an ask folder and a never folder is refused, not asked."""
    from workbench.providers.claude import FolderGuard
    proj, ak, nv = tmp_path / "p", tmp_path / "ak", tmp_path / "nv"
    for d in (proj, ak, nv):
        d.mkdir()
    g = FolderGuard(proj, [LinkedFolder(ak.resolve(), "../ak", "ask", "x"), LinkedFolder(nv.resolve(), "../nv", "never", "x")])
    cmd = ("Bash", {"command": "cp ../ak/x ../nv/"})
    out = await g.hook(pre_tool(*cmd), "t1", {})
    assert decision(out) == "deny" and out["hookSpecificOutput"]["permissionDecisionReason"] == "../nv is off limits for this project."

    async def ask(a):
        raise AssertionError("must not ask")
    r = await make_can_use_tool("impl", ask, g)(*cmd, ctx())
    assert r.behavior == "deny" and r.message == "../nv is off limits for this project."


async def test_unnamed_folders_fenced_in_run_step_and_follow_up(monkeypatch, tmp_path):
    """I1: never folders the step does not name are refused, in follow-ups too; they are not added as dirs."""
    from workbench.providers import claude
    seen = []

    class Client:
        def __init__(self, options): seen.append(options)
        async def connect(self): ...
        async def disconnect(self): ...
        async def query(self, p): ...
        async def receive_response(self):
            yield result()

    monkeypatch.setattr(claude, "ClaudeSDKClient", Client)
    nv = (tmp_path / "nv").resolve()
    fenced = [LinkedFolder(nv, "../nv", "never", "x")]

    async def on_event(e): ...
    async def ask(a): return "allow_once"
    p = claude.ClaudeCodeProvider()
    await p.run_step(StepRequest(1, "s", "go", tmp_path / "p", [], None, None, fenced), on_event, ask)
    await p.follow_up("sess", tmp_path / "p", "why?", on_event, fenced)
    for o in seen:
        assert o.add_dirs == []
        [m] = o.hooks["PreToolUse"]
        out = await m.hooks[-1](pre_tool("Read", {"file_path": "../nv/a"}), "t1", {})
        assert decision(out) == "deny"


async def test_question_hook_asks_only_for_ask_user_question():
    from workbench.providers.claude import ask_questions
    out = await ask_questions(pre_tool("AskUserQuestion", {"questions": []}), "t1", {"signal": None})
    assert out["hookSpecificOutput"]["permissionDecision"] == "ask"
    assert await ask_questions(pre_tool("Bash", {"command": "ls"}), "t1", {"signal": None}) == {}


async def test_question_answer_and_skip_map_to_sdk_results():
    from workbench.providers import claude
    from workbench.providers.base import QuestionAsk
    seen = []

    def ask_with(v):
        async def ask(a):
            seen.append(a)
            return v
        return ask

    qs = [{"question": "Colour?", "header": "Colour", "options": [], "multiSelect": False}]
    r = await make_can_use_tool("s", ask_with({"Colour?": "Blue"}))("AskUserQuestion", {"questions": qs}, ctx())
    assert seen[0] == QuestionAsk("s", qs)
    if claude.ANSWERS_VIA_INPUT:
        assert r.behavior == "allow" and r.updated_input == {"questions": qs, "answers": {"Colour?": "Blue"}}
    else:
        assert r.behavior == "deny" and r.message == "The user answered: Colour?: Blue"
    r = await make_can_use_tool("s", ask_with(None))("AskUserQuestion", {"questions": qs}, ctx())
    assert r.behavior == "deny" and r.message == claude.SKIP_MSG



def test_options_model_only_when_set():
    from pathlib import Path
    from workbench.providers import claude
    p = claude.ClaudeCodeProvider()
    assert p._options(Path(".")).model is None
    assert p._options(Path("."), model="opus").model == "opus"


async def test_cancel_survives_a_cli_that_already_exited():
    from workbench.providers import claude

    class Gone:  # the SDK raises like this when its subprocess is already gone
        async def interrupt(self): raise RuntimeError("not connected")
        async def disconnect(self): raise AttributeError("'NoneType' object has no attribute 'returncode'")

    p = claude.ClaudeCodeProvider()
    p._clients[(1, "s")] = Gone()
    await p.cancel(1, "s")  # must not raise: Stop has to finish
    assert (1, "s") in p._cancelled


# --- background subagents ---
from claude_agent_sdk import TaskNotificationMessage, TaskStartedMessage, TaskUpdatedMessage


def started(tid, name, task_type="local_agent"):
    return TaskStartedMessage(subtype="task_started", data={}, task_id=tid, description=name, uuid="u",
                              session_id="s1", task_type=task_type)


def finished(tid, status="completed"):
    return TaskNotificationMessage(subtype="task_notification", data={}, task_id=tid, status=status,
                                   output_file="", summary="", uuid="u", session_id="s1")


def turns_client(turns, log):
    """A fake SDK client: each receive_response() call plays the next turn (a list, or a coroutine fn to await)."""
    class Client:
        def __init__(self, *a, **k): ...
        async def connect(self): ...
        async def disconnect(self): ...
        async def query(self, p): ...
        async def interrupt(self): ...

        async def receive_response(self):
            log.append("turn")
            t = turns[len(log) - 1] if len(log) <= len(turns) else None
            if t is None:
                import asyncio
                await asyncio.sleep(5)
                return
            if callable(t):
                await t()
                return
            for m in t:
                yield m
    return Client


async def run_with(monkeypatch, turns):
    from pathlib import Path
    from workbench.providers import claude
    log, evs = [], []
    monkeypatch.setattr(claude, "ClaudeSDKClient", turns_client(turns, log))

    async def on_event(e): evs.append(e)
    async def ask(a): return "deny"
    r = await claude.ClaudeCodeProvider().run_step(StepRequest(1, "s", "go", Path("."), [], None, None), on_event, ask)
    return r, log, [e.data.get("status") for e in evs if e.kind == "subagent"], evs


async def test_step_waits_for_background_subagent(monkeypatch):
    r, log, subs, _ = await run_with(monkeypatch, [
        [started("t1", "Task 1"), assistant(TextBlock(text="waiting")), result(total_cost_usd=0.10)],
        [finished("t1"), assistant(TextBlock(text="all done")), result(total_cost_usd=0.30)],
    ])
    assert r.ok and r.summary == "all done" and r.cost_usd == 0.30
    assert len(log) == 2 and subs == ["started", "waiting", "completed"]


async def test_step_waits_briefly_for_wake_turn_after_subagent_ended(monkeypatch):
    r, log, _, _ = await run_with(monkeypatch, [
        [started("t1", "Task 1"), assistant(TextBlock(text="first")), finished("t1"), result()],
        [assistant(TextBlock(text="merged")), result()],
    ])
    assert r.summary == "merged" and len(log) == 2


async def test_step_ends_when_no_wake_turn_comes(monkeypatch):
    import time
    from workbench.providers import claude
    monkeypatch.setattr(claude, "WAKE_WAIT_S", 0.05)
    t0 = time.monotonic()
    r, _, _, _ = await run_with(monkeypatch, [
        [started("t1", "Task 1"), assistant(TextBlock(text="first")), finished("t1"), result()],
    ])
    assert r.ok and r.summary == "first" and time.monotonic() - t0 < 0.5


async def test_background_shell_does_not_hold_step(monkeypatch):
    r, log, subs, _ = await run_with(monkeypatch, [
        [started("b1", "dev server", task_type="local_bash"), assistant(TextBlock(text="up")), result()],
    ])
    assert r.summary == "up" and len(log) == 1 and subs == []


async def test_killed_update_counts_as_stopped(monkeypatch):
    killed = TaskUpdatedMessage(subtype="task_updated", data={}, task_id="t1", patch={"status": "killed"},
                                status="killed")
    r, _, subs, evs = await run_with(monkeypatch, [
        [started("t1", "Task 1"), result()],
        [killed, assistant(TextBlock(text="ok")), result()],
    ])
    assert subs == ["started", "waiting", "stopped"] and r.summary == "ok"
    assert [e.data.get("name") for e in evs if e.kind == "subagent" and e.data["status"] == "stopped"] == ["Task 1"]


def test_result_with_no_turns_sets_no_turn():
    r = result_to_step(result(num_turns=0), "")
    assert not r.ok and r.no_turn
    assert not result_to_step(result(), "").no_turn


def queued_client(turns, box):
    """A fake client whose turns start when query() is called, like the CLI: interrupt() while idle yields nothing."""
    import asyncio

    class Client:
        def __init__(self, *a, **k):
            self.q, self.turns = asyncio.Queue(), list(turns)
            box.append(self)
        async def connect(self): ...
        async def disconnect(self): self.q.put_nowait(None)
        async def interrupt(self): ...
        async def query(self, p):
            if self.turns:
                await self.q.put(self.turns.pop(0))

        async def receive_response(self):
            t = await self.q.get()
            for m in t or []:
                yield m
    return Client


async def test_steer_while_waiting_for_subagent_does_not_hang(monkeypatch):
    import asyncio
    from pathlib import Path
    from workbench.providers import claude
    box = []
    monkeypatch.setattr(claude, "WAKE_WAIT_S", 0.05)
    monkeypatch.setattr(claude, "ClaudeSDKClient", queued_client([
        [started("t1", "Task 1"), assistant(TextBlock(text="waiting")), result()],
        [assistant(TextBlock(text="noted")), finished("t1"), assistant(TextBlock(text="done")), result()],
    ], box))
    p = claude.ClaudeCodeProvider()

    async def on_event(e): ...
    async def ask(a): return "deny"
    t = asyncio.create_task(p.run_step(StepRequest(1, "s", "go", Path("."), [], None, None), on_event, ask))
    for _ in range(50):  # until the first turn is over and the step waits for the subagent
        await asyncio.sleep(0.01)
        if box and box[0].q.empty() and len(box[0].turns) == 1:
            break
    await asyncio.sleep(0.02)
    await p.steer(1, "s", "also add docs")
    r = await asyncio.wait_for(t, 2)
    assert r.ok and r.summary == "done"


async def test_error_result_ends_step_even_with_subagents_running(monkeypatch):
    r, log, _, _ = await run_with(monkeypatch, [
        [started("t1", "Task 1"), result(is_error=True, subtype="error_max_budget_usd", result="Budget exceeded")],
    ])
    assert not r.ok and len(log) == 1


async def test_empty_wake_turn_keeps_waiting_for_the_other_subagents(monkeypatch):
    # run 5: Task 6 ended, its wake-up turn came back with no turns while Tasks 4 and 5 still ran
    r, log, subs, _ = await run_with(monkeypatch, [
        [started("t4", "Task 4"), started("t6", "Task 6"), assistant(TextBlock(text="waiting on 4 and 6")), result()],
        [finished("t6"), result(num_turns=0)],
        [finished("t4"), assistant(TextBlock(text="all done")), result()],
    ])
    assert r.ok and r.summary == "all done" and len(log) == 3
    assert subs.count("completed") == 2


async def test_follow_up_stops_waiting_for_subagents_after_a_ceiling(monkeypatch):
    import asyncio
    from pathlib import Path
    from workbench.providers import claude
    monkeypatch.setattr(claude, "FOLLOW_UP_WAIT_S", 0.05)
    monkeypatch.setattr(claude, "ClaudeSDKClient", queued_client([
        [started("t1", "Task 1"), assistant(TextBlock(text="started it")), result()],
    ], []))

    async def on_event(e): ...
    r = await asyncio.wait_for(claude.ClaudeCodeProvider().follow_up("s1", Path("."), "go", on_event), 2)
    assert r.ok and r.summary == "started it"


async def test_untracked_or_repeated_ends_emit_nothing(monkeypatch):
    killed = TaskUpdatedMessage(subtype="task_updated", data={}, task_id="t1", patch={"status": "completed"}, status="completed")
    r, log, subs, _ = await run_with(monkeypatch, [
        [started("b1", "dev server", task_type="local_bash"), finished("b1"), started("t1", "Task 1"), result()],
        [finished("t1"), killed, assistant(TextBlock(text="ok")), result()],
    ])
    assert subs == ["started", "waiting", "completed"] and len(log) == 2


def test_subagent_records_name_the_agent_call_that_started_them():
    sub = AssistantMessage(content=[TextBlock("from the subagent")], model="m", parent_tool_use_id="toolu_1")
    assert to_events(sub)[0].data["agent"] == "toolu_1"
    assert "agent" not in to_events(assistant(TextBlock("main")))[0].data


def test_live_usage_counts_each_response_once_at_its_latest():
    from workbench.providers.claude import LiveUsage
    lu = LiveUsage()
    u = lambda out: {"input_tokens": 1000, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "output_tokens": out}
    m = lambda mid, out: AssistantMessage(content=[], model="claude-sonnet-5-5", message_id=mid, usage=u(out))
    assert lu.add(m("a", 10)) == {"tokens": 1010, "usd": pytest.approx((1000 * 2 + 10 * 10) / 1e6)}
    assert lu.add(m("a", 50)) is None  # too soon to show again, but counted
    lu.at = 0
    got = lu.add(m("b", 0))
    assert got["tokens"] == 1050 + 1000  # "a" once, at 50 output tokens


def test_read_only_commands_need_no_ask():
    from workbench.providers.claude import _read_only
    # run 6's Branch review: auto mode handed this to Workbench, which asked
    assert _read_only('grep -n "gate ms\\|INFO\\|latency" "C:/Users/x/.workbench/runs/6/inputs/d.md"; '
                      'git log --oneline a563ecaf..HEAD -- api/routes/chat/strategies/jira_analytics.py | head -3; '
                      'grep -n "verified_at" flow-doc/api-reference.md | head -2')
    assert _read_only("ls -la && wc -c a.txt 2>&1")
    assert _read_only("git status >/dev/null 2>&1 || echo no")
    for cmd in ("grep x a > out.txt", "cat a | xargs rm", "git push", "git branch new", "rm -rf build",
                "echo $(curl evil)", "grep x a\nrm -rf /", "find . -delete", "sed -i s/a/b/ f",
                "git diff --output=f", 'grep "unclosed', "", "FOO=1 grep x", "head a >> b"):
        assert not _read_only(cmd), cmd
    # read commands that can still write or run something through a flag, an operator or an expansion
    for cmd in ("cat a |& rm b", "echo x >| f", "echo a#; rm b", "(rm b)", "echo x > 1", "cat <> f",
                "sort -o f a", "sort -uof a", "sort --out=f a", "sort --compress-program=./x a", "uniq a f",
                "tree -o f", "tree -R -H . -L 1", "file -C -m magic", "rg --pre ./x.sh p", "rg --hostname-bin=./x p",
                "git grep -Osh p", "git grep --open-files-in-pager=sh p", "git diff --ext-diff", "git show --textconv x",
                "git log --outp=f", "sort {-o,f} a", "sort $FLAGS a", "sort $'\\x2do' f a", "rg $\"--pre\" x p"):
        assert not _read_only(cmd), cmd
    for cmd in ("cat a | sort -u -r | uniq -c", "sort -k2,2 -t, a | head", 'grep -n "end$" a', 'rg "a$|b" src',
                "git grep -n -e foo", "git diff -O order.txt", "tree -L 2", "grep -n '#' a", "ls 2>&1"):
        assert _read_only(cmd), cmd


async def test_read_only_bash_is_allowed_without_asking():
    from workbench.providers.claude import make_can_use_tool, PermissionResultAllow
    asked = []
    async def ask(a): asked.append(a); return "deny"
    f = make_can_use_tool("s", ask)
    assert isinstance(await f("Bash", {"command": "git log --oneline | head -3"}, ctx()), PermissionResultAllow)
    assert not asked
    await f("Bash", {"command": "git push"}, ctx())
    assert len(asked) == 1
    await f("Bash", {"command": "cat .env"}, ctx())  # a secret is still refused, not allowed
    assert len(asked) == 1


def test_a_steps_context_report_follows_the_main_agent():
    from claude_agent_sdk import ToolResultBlock, UserMessage
    from workbench.providers.claude import ContextStats
    s = ContextStats()
    def said(mid, ctx, blocks=(), parent=None):
        return AssistantMessage(content=list(blocks), model="claude-opus-5-5", message_id=mid, parent_tool_use_id=parent,
                                usage={"input_tokens": 1, "cache_read_input_tokens": ctx - 11, "cache_creation_input_tokens": 10})
    s.add(said("m1", 100, [ToolUseBlock(id="t1", name="Bash", input={"command": "cat big"})]))
    s.add(said("m1", 100))  # one response, split into a message per block
    s.add(UserMessage(content=[ToolResultBlock(tool_use_id="t1", content="x" * 500)]))
    s.add(said("sub", 9000, [ToolUseBlock(id="t9", name="Read", input={"file_path": "f"})], parent="agent-1"))
    s.add(UserMessage(content=[ToolResultBlock(tool_use_id="t9", content="y" * 900)], parent_tool_use_id="agent-1"))
    s.add(said("m2", 700))
    assert s.report() == {"calls": 2, "first": 100, "peak": 700, "last": 700,
                          "largest": [{"name": "Bash", "target": "cat big", "chars": 500}]}
    assert ContextStats().report() is None


def _png(path, w, h):
    import struct, zlib
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + b"\x80" * (w * 3) for _ in range(h))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


@pytest.mark.skipif(not shutil.which("sips"), reason="sips is macOS only")
async def test_large_screenshot_is_read_as_a_smaller_copy(tmp_path):
    import subprocess
    from workbench.providers import claude
    proj = tmp_path / "p"
    (proj / "shots").mkdir(parents=True)
    big, small, outside = proj / "shots" / "big.png", proj / "small.png", tmp_path / "out.png"
    _png(big, 2200, 1440), _png(small, 800, 600), _png(outside, 2200, 1440)
    before = big.read_bytes()
    hook = claude.shrink_images(proj)
    got = await hook({"tool_name": "Read", "tool_input": {"file_path": "shots/big.png"}}, None, None)
    out = got["hookSpecificOutput"]
    assert out["permissionDecision"] == "allow"
    size = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", out["updatedInput"]["file_path"]],
                          capture_output=True, text=True).stdout
    assert "pixelWidth: 1280" in size and "pixelHeight: 838" in size
    assert big.read_bytes() == before  # the project's file is never changed
    for inp in ({"tool_name": "Read", "tool_input": {"file_path": str(small)}},
                {"tool_name": "Read", "tool_input": {"file_path": str(outside)}},
                {"tool_name": "Edit", "tool_input": {"file_path": str(big)}}):
        assert await hook(inp, None, None) == {}


async def test_a_failing_shrink_reads_the_original(tmp_path, monkeypatch):
    import subprocess
    from workbench.providers import claude

    def slow(p):
        raise subprocess.TimeoutExpired("sips", 30)
    monkeypatch.setattr(claude, "shrunk", slow)
    _png(tmp_path / "a.png", 10, 10)
    assert await claude.shrink_images(tmp_path)({"tool_name": "Read", "tool_input": {"file_path": "a.png"}}, None, None) == {}
