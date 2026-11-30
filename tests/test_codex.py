import asyncio
import json
import sys
import textwrap

import pytest

from workbench.linked import LinkedFolder
from workbench.providers.base import StepRequest
from workbench.providers.cli import Acc
from workbench.providers.codex import CodexProvider, parse_codex

THREAD = {"type": "thread.started", "thread_id": "th-1"}
LINES = [
    THREAD, {"type": "turn.started"},
    {"type": "item.completed", "item": {"id": "i0", "type": "reasoning", "text": "Look at the fee table first."}},
    {"type": "item.completed", "item": {"id": "i1", "type": "command_execution", "command": "mvn -q test",
                                        "aggregated_output": "ok", "exit_code": 0, "status": "completed"}},
    {"type": "item.completed", "item": {"id": "i2", "type": "file_change", "status": "completed",
                                        "changes": [{"path": "a.py", "kind": "update"}, {"path": "b.py", "kind": "add"}]}},
    {"type": "item.completed", "item": {"id": "i3", "type": "mcp_tool_call", "server": "jira", "tool": "jira_read",
                                        "status": "completed"}},
    {"type": "item.completed", "item": {"id": "i4", "type": "agent_message", "text": "Done: 2 files changed."}},
    {"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 20}},
]
PROMPT = 'Fix the fee cap.\nUse "quotes" & 100% care.'


def stub(tmp_path, lines, code=0, stderr="", sleep=0):
    """A stand-in for the CLI: records argv and stdin in call.json, prints `lines` (dicts as JSON)."""
    f = tmp_path / "stub.py"
    f.write_text(textwrap.dedent(f"""
        import json, sys, time
        json.dump({{"argv": sys.argv[1:], "stdin": sys.stdin.read()}}, open({str(tmp_path / 'call.json')!r}, "w"))
        for l in {lines!r}:
            print(json.dumps(l) if isinstance(l, dict) else l, flush=True)
        time.sleep({sleep})
        sys.stderr.write({stderr!r})
        sys.exit({code})
    """), encoding="utf-8")
    return [sys.executable, str(f)]


def call(tmp_path):
    return json.loads((tmp_path / "call.json").read_text())


def req(tmp_path, folders=(), resume=None):
    cwd = tmp_path / "proj"
    cwd.mkdir(exist_ok=True)
    return StepRequest(1, "impl", PROMPT, cwd, list(folders), resume, 5.0)


async def collect(p, r):
    seen = []

    async def on_event(e):
        seen.append(e)

    async def ask(a):
        raise AssertionError("CLI providers never ask")

    return await p.run_step(r, on_event, ask), seen


def test_parse_codex_events():
    acc = Acc()
    evs = [e for line in LINES for e in parse_codex(line, acc)]
    assert [(e.kind, e.data) for e in evs] == [
        ("session", {"session_id": "th-1"}),
        ("thinking", {"text": "Look at the fee table first."}),
        ("tool", {"verb": "Ran", "target": "mvn -q test", "meta": "exit 0", "diff": None}),
        ("tool", {"verb": "Edited", "target": "a.py", "meta": None, "diff": None}),
        ("tool", {"verb": "Created", "target": "b.py", "meta": None, "diff": None}),
        ("tool", {"verb": "Called", "target": "jira_read", "meta": "jira", "diff": None}),
        ("text", {"text": "Done: 2 files changed."})]
    assert (acc.session, acc.usage["input_tokens"], acc.summary, acc.error) == ("th-1", 100, "Done: 2 files changed.", None)


def test_parse_codex_failures_and_unknowns():
    acc = Acc()
    assert parse_codex({"type": "item.started", "item": {"type": "command_execution", "command": "x"}}, acc) == []
    assert parse_codex({"type": "item.completed", "item": {"type": "something_new"}}, acc) == []
    parse_codex({"type": "turn.failed", "error": {"message": "stream disconnected"}}, acc)
    assert acc.error == "stream disconnected"


async def test_run_step_streams_and_passes_prompt_on_stdin(tmp_path):
    fe, ro = tmp_path / "fe", tmp_path / "ro"
    fe.mkdir()
    gone = tmp_path / "gone"  # M7: a saved folder that no longer exists is not passed
    folders = [LinkedFolder(fe, "../fe", "rw", "x"), LinkedFolder(ro, "../ro", "read", "x"),
               LinkedFolder(tmp_path / "no", "../no", "ask", "x"), LinkedFolder(gone, "../gone", "rw", "x")]
    res, seen = await collect(CodexProvider(stub(tmp_path, LINES)), req(tmp_path, folders))
    assert (res.ok, res.session_id, res.cost_usd, res.tokens, res.summary) == (True, "th-1", 0.0, 120, "Done: 2 files changed.")
    assert seen[0].kind == "session" and len(seen) == 8
    assert seen[-1].data["verb"] == "No price for"  # no model set and no session log: the tokens count, no dollars
    c = call(tmp_path)
    assert c["stdin"] == PROMPT
    assert c["argv"] == ["exec", "--json", "--skip-git-repo-check", "--sandbox", "workspace-write",
                         "--add-dir", str(fe), "-"]  # no -C: the process cwd is the project, so its path stays off argv


async def test_resume_and_follow_up_use_exec_resume(tmp_path):
    p = CodexProvider(stub(tmp_path, LINES))
    await collect(p, req(tmp_path, resume="th-0"))
    assert call(tmp_path)["argv"][-3:] == ["resume", "th-0", "-"]

    async def on_event(e): ...
    r = await p.follow_up("th-1", tmp_path, "Why a.py?", on_event)
    c = call(tmp_path)
    assert c["argv"][-3:] == ["resume", "th-1", "-"] and c["stdin"] == "Why a.py?" and r.session_id == "th-1"


async def test_cli_failure_reports_stderr_tail(tmp_path):
    p = CodexProvider(stub(tmp_path, ["not json", THREAD], code=1, stderr="line1\nError: not logged in\n"))
    res, seen = await collect(p, req(tmp_path))
    assert not res.ok and res.session_id == "th-1" and res.error == "Error: not logged in"
    assert [e.kind for e in seen] == ["session"]


async def test_turn_failed_fails_the_step_even_with_exit_0(tmp_path):
    p = CodexProvider(stub(tmp_path, [THREAD, {"type": "turn.failed", "error": {"message": "quota exceeded"}}]))
    res, _ = await collect(p, req(tmp_path))
    assert not res.ok and res.error == "quota exceeded"


async def test_cancel_kills_the_cli(tmp_path):
    p = CodexProvider(stub(tmp_path, [THREAD], sleep=30))
    t = asyncio.create_task(collect(p, req(tmp_path)))
    for _ in range(1000):
        if p._procs:
            break
        await asyncio.sleep(0.01)
    await p.cancel(1, "impl")
    res, _ = await asyncio.wait_for(t, 10)
    assert not res.ok and res.error == "cancelled"


async def test_steer_is_refused_in_plain_words():
    with pytest.raises(ValueError, match="Codex can't take messages during a step. Ask it a follow-up"):
        await CodexProvider().steer(1, "impl", "hi")


def test_available_follows_path(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert CodexProvider().available() == (False, "codex was not found on PATH")
    monkeypatch.setattr("shutil.which", lambda name: "C:/bin/codex.cmd")
    assert CodexProvider().available() == (True, "C:/bin/codex.cmd")


async def test_missing_cli_fails_the_step_without_spawning(monkeypatch, tmp_path):
    monkeypatch.setattr("shutil.which", lambda name: None)
    res, _ = await collect(CodexProvider(), req(tmp_path))
    assert not res.ok and res.error == "codex was not found on PATH"


@pytest.mark.parametrize("name", ["R&D", "x%PATH%y", "a^b", "say!hi"])
async def test_cmd_shim_refuses_folders_cmd_would_misread(tmp_path, name):
    """I5: a .cmd/.bat shim runs through cmd.exe, which reads & % ^ ! " | < > in an unquoted argument as syntax."""
    fe = tmp_path / name
    fe.mkdir()
    shim = tmp_path / "bin" / "codex.CMD"
    res, seen = await collect(CodexProvider([str(shim)]), req(tmp_path, [LinkedFolder(fe, "../x", "rw", "x")]))
    assert not res.ok and seen == []
    assert res.error == (f"Codex can't be started with the folder {fe}: Windows would read a character in its name "
                         "as a command. Rename the folder, or use Claude Code for this step.")


async def test_cmd_shim_runs_with_plain_folders(tmp_path):
    from workbench.providers.cli import unsafe_for_cmd
    assert unsafe_for_cmd(["C:/a.cmd", "exec", "--add-dir", "C:/work/My Repo (old)/x-y_z.1"]) is None
    assert unsafe_for_cmd(["/usr/bin/codex", "--add-dir", "C:/R&D"]) is None  # not a shim: no cmd.exe
    assert unsafe_for_cmd(["C:/a.bat", "--add-dir=C:/R&D"]) == "C:/R&D"
    for bad in ['q"t', "a|b", "a<b", "a>b"]:
        assert unsafe_for_cmd(["C:/a.cmd", "-x", bad]) == bad



async def test_stop_and_task_cancel_leave_no_cancelled_key(tmp_path):
    """M8: Stop's task.cancel() can land before _run resumes; the key must not leak."""
    p = CodexProvider(stub(tmp_path, [THREAD], sleep=30))
    t = asyncio.create_task(collect(p, req(tmp_path)))
    for _ in range(1000):
        if p._procs:
            break
        await asyncio.sleep(0.01)
    await p.cancel(1, "impl")
    t.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t
    assert p._cancelled == set() and p._procs == {}


async def test_a_line_over_the_limit_fails_the_step(tmp_path):
    """M9: a too-long JSONL line ends the step with a plain error, not a raw ValueError."""
    p = CodexProvider(stub(tmp_path, [THREAD, "x" * 5000]))
    p.line_limit = 1000
    res, _ = await collect(p, req(tmp_path))
    assert not res.ok and res.error == "Codex printed a line over 16 MiB, so Workbench stopped reading it."



async def test_model_flag_only_when_set(tmp_path):
    p = CodexProvider(stub(tmp_path, LINES))
    r = req(tmp_path)
    await collect(p, r)
    assert "-m" not in call(tmp_path)["argv"]
    r.model = "gpt-5.1-codex"
    await collect(p, r)
    argv = call(tmp_path)["argv"]
    assert argv[argv.index("-m") + 1] == "gpt-5.1-codex" and argv[-1] == "-"


def test_effort_sets_codex_reasoning_effort():
    from workbench.providers.codex import CodexProvider
    a = CodexProvider()._args([], None, "gpt-5.6-luna", "ultra")
    assert a[a.index("-c") + 1] == "model_reasoning_effort=ultra"
    assert "-c" not in CodexProvider()._args([], None)


async def test_run_prices_the_session_log_and_follow_up_keeps_the_model(tmp_path, monkeypatch):
    home = tmp_path / "codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    log = home / "sessions" / "rollout-th-1.jsonl"
    log.parent.mkdir(parents=True)
    count = {"type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {
        "input_tokens": 1000, "cached_input_tokens": 400, "output_tokens": 100}}}}
    log.write_text(json.dumps({"type": "turn_context", "payload": {"model": "gpt-6-luna"}}) + "\n"
                   + json.dumps(count) + "\n")
    p = CodexProvider(stub(tmp_path, LINES))
    res, _ = await collect(p, req(tmp_path))
    assert res.tokens == 1100 and res.cost_usd == pytest.approx((600 * .1 + 400 * .01 + 100 * .5) / 1e6)

    async def on_event(e): ...
    again = await p.follow_up("th-1", tmp_path, "why?", on_event, model="gpt-6-luna", effort="low")
    argv = call(tmp_path)["argv"]
    assert argv[argv.index("-m") + 1] == "gpt-6-luna" and "model_reasoning_effort=low" in argv
    assert again.tokens == 0  # the log gained nothing, so the earlier call isn't counted again


async def test_models_come_from_the_app_server(tmp_path):
    f = tmp_path / "server.py"
    f.write_text(textwrap.dedent("""
        import json, sys
        for line in sys.stdin:
            m = json.loads(line)
            if "id" not in m: continue
            r = {} if m["method"] == "initialize" else {"data": [
                {"id": "gpt-x", "displayName": "GPT X", "isDefault": True, "hidden": False,
                 "supportedReasoningEfforts": [{"reasoningEffort": "low"}, {"reasoningEffort": "max"}]},
                {"id": "secret", "hidden": True}], "nextCursor": None}
            print(json.dumps({"id": m["id"], "result": r}), flush=True)
    """), encoding="utf-8")
    assert await CodexProvider([sys.executable, str(f)]).models() == [
        {"id": "gpt-x", "name": "GPT X", "description": "", "efforts": ["low", "max"], "default": True}]
