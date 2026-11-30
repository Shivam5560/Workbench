import json
import sys
import textwrap
from pathlib import Path

from workbench.linked import LinkedFolder
from workbench.providers.base import StepRequest
from workbench.providers.cli import Acc
from workbench.providers.copilot import CopilotProvider, parse_copilot

# Copilot's JSONL schema is not published: these lines are the shape parse_copilot assumes.
LINES = [
    {"type": "session.start", "data": {"sessionId": "cp-123456"}},
    {"type": "assistant.reasoning", "data": {"content": "Check the tests first."}},
    {"type": "tool.execution_start", "data": {"toolName": "bash", "arguments": {"command": "npm test"}}},
    {"type": "tool.execution_start", "data": {"toolName": "edit", "arguments": {"path": "src/a.ts"}}},
    {"type": "assistant.message_delta", "data": {"deltaContent": "Do"}},
    {"type": "assistant.message", "data": {"content": "Done: fixed the test."}},
    {"type": "result", "usage": {"inputTokens": 10, "outputTokens": 5}},
    {"type": "brand.new.thing", "data": {"x": 1}},
]
PROMPT = 'Fix it. "Quotes" & 100% sure'


def stub(tmp_path, lines, stderr=""):
    """Records argv and the prompt file's text that -p names, then prints `lines`."""
    f = tmp_path / "stub.py"
    f.write_text(textwrap.dedent(f"""
        import json, re, sys
        a = sys.argv[1:]
        m = re.search(r"in the file (.+\\.md)\\. Read", a[1])
        json.dump({{"argv": a, "prompt": open(m.group(1), encoding="utf-8").read()}}, open({str(tmp_path / 'call.json')!r}, "w"))
        for l in {lines!r}:
            print(json.dumps(l), flush=True)
        sys.stderr.write({stderr!r})
    """), encoding="utf-8")
    return [sys.executable, str(f)]


def call(tmp_path):
    return json.loads((tmp_path / "call.json").read_text())


async def on_event(e): ...


def test_patch_edits_name_their_files():
    patch = "*** Begin Patch\n*** Update File: /p/a.py\n@@\n-x\n+y\n*** Add File: /p/b.py\n+z\n*** Delete File: /p/c.py\n*** End Patch\n"
    evs = parse_copilot({"type": "tool.execution_start", "data": {"toolName": "apply_patch", "arguments": patch}}, Acc())
    assert [(e.data["verb"], e.data["target"]) for e in evs] == [
        ("Edited", "/p/a.py"), ("Created", "/p/b.py"), ("Deleted", "/p/c.py")]


def test_a_denied_tool_is_shown_as_blocked():
    acc = Acc()
    parse_copilot({"type": "tool.execution_start", "data": {"toolCallId": "c1", "toolName": "bash",
                                                            "arguments": {"command": "rm x"}}}, acc)
    ok = {"type": "tool.execution_complete", "data": {"toolCallId": "c1", "success": True}}
    assert parse_copilot(ok, acc) == []
    no = {"type": "tool.execution_complete", "data": {"toolCallId": "c1", "success": False,
                                                      "error": {"code": "denied", "message": "Permission denied"}}}
    assert [e.data for e in parse_copilot(no, acc)] == [
        {"verb": "Blocked", "target": "rm x", "meta": "denied", "diff": None}]


def test_parse_copilot_reads_what_it_knows():
    acc = Acc()
    evs = [e for line in LINES for e in parse_copilot(line, acc)]
    assert [(e.kind, e.data) for e in evs] == [
        ("session", {"session_id": "cp-123456"}),
        ("thinking", {"text": "Check the tests first."}),
        ("tool", {"verb": "Tried to run", "target": "npm test", "meta": None, "diff": None}),
        ("tool", {"verb": "Edited", "target": "src/a.ts", "meta": None, "diff": None}),
        ("text", {"text": "Done: fixed the test."})]
    assert (acc.summary, acc.error) == ("Done: fixed the test.", None)
    parse_copilot({"type": "session.error", "data": {"message": "Not logged in"}}, acc)
    assert acc.error == "Not logged in"


async def test_run_step_flags_prompt_file_and_folders(tmp_path):
    prompts, fe, ro = tmp_path / "prompts", tmp_path / "fe", tmp_path / "ro"
    fe.mkdir()
    ro.mkdir()
    folders = [LinkedFolder(fe, "../fe", "rw", "x"), LinkedFolder(ro, "../ro", "read", "x"),
               LinkedFolder(tmp_path / "a", "../a", "ask", "x"), LinkedFolder(tmp_path / "n", "../n", "never", "x")]
    cwd = tmp_path / "proj"
    cwd.mkdir()
    p = CopilotProvider(stub(tmp_path, LINES), prompts=prompts)
    res = await p.run_step(StepRequest(1, "impl", PROMPT, cwd, folders, None, 5.0), on_event, None)
    c = call(tmp_path)
    own = Path(c["argv"][7].removeprefix("--add-dir="))  # M3: a folder of its own, not the shared prompts folder
    assert own.parent == prompts and str(own / "1-impl.md") in c["argv"][1]
    assert c["prompt"] == PROMPT and c["argv"][0] == "-p"
    assert c["argv"][2:] == ["--output-format=json", "--no-ask-user", "--allow-tool=read", "--allow-tool=write",
                             "--deny-tool=shell", f"--add-dir={own}", f"--add-dir={fe}", f"--add-dir={ro}"]
    assert (res.ok, res.session_id, res.tokens, res.summary) == (True, "cp-123456", 0, "Done: fixed the test.")
    assert list(prompts.iterdir()) == []  # the prompt file and its folder are gone after the call


async def test_session_from_resume_hint_and_follow_up(tmp_path):
    p = CopilotProvider(stub(tmp_path, [{"type": "assistant.message", "data": {"content": "Hi."}}],
                             stderr="Resume this session with copilot --resume=cp-999999\n"), prompts=tmp_path / "prompts")
    cwd = tmp_path / "proj"
    cwd.mkdir()
    res = await p.run_step(StepRequest(1, "impl", "go", cwd, [], None, 5.0), on_event, None)
    assert res.ok and res.session_id == "cp-999999"
    r = await p.follow_up("cp-999999", cwd, "Why?", on_event)
    c = call(tmp_path)
    assert c["argv"][-1] == "--resume=cp-999999" and c["prompt"] == "Why?" and r.session_id == "cp-999999"


def test_available_follows_path(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert CopilotProvider().available() == (False, "copilot was not found on PATH")



async def test_model_flag_only_when_set(tmp_path):
    cwd = tmp_path / "proj"
    cwd.mkdir()
    p = CopilotProvider(stub(tmp_path, LINES), prompts=tmp_path / "prompts")
    await p.run_step(StepRequest(1, "impl", "go", cwd, [], None, 5.0), on_event, None)
    assert not any(a.startswith("--model") for a in call(tmp_path)["argv"])
    await p.run_step(StepRequest(1, "impl", "go", cwd, [], None, 5.0, model="gpt-5"), on_event, None)
    assert "--model=gpt-5" in call(tmp_path)["argv"]


async def test_effort_flag_and_usage_from_the_session_log(tmp_path, monkeypatch):
    home = tmp_path / "cp-home"
    monkeypatch.setenv("COPILOT_HOME", str(home))
    log = home / "session-state" / "cp-123456" / "events.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text(json.dumps({"type": "session.usage_record", "data": {"usage": {"copilotUsage": {"tokenDetails": [
        {"tokenType": "output", "tokenCount": 1000, "costPerBatch": 50_000_000_000, "batchSize": 1_000_000,
         "model": "mai"}]}}}}) + "\n")
    cwd = tmp_path / "proj"
    cwd.mkdir()
    p = CopilotProvider(stub(tmp_path, LINES), prompts=tmp_path / "prompts")
    res = await p.run_step(StepRequest(1, "impl", "go", cwd, [], None, 5.0, effort="high"), on_event, None)
    assert "--reasoning-effort=high" in call(tmp_path)["argv"]
    assert res.tokens == 1000 and round(res.cost_usd, 9) == 0.0005
    again = await p.follow_up("cp-123456", cwd, "why?", on_event)
    assert again.tokens == 0  # nothing new in the log


async def test_models_come_from_the_headless_server(tmp_path):
    f = tmp_path / "server.py"
    f.write_text(textwrap.dedent("""
        import json, sys
        def read():
            n = 0
            while True:
                h = sys.stdin.buffer.readline()
                if h.lower().startswith(b"content-length:"): n = int(h.split(b":")[1])
                elif not h.strip(): return json.loads(sys.stdin.buffer.read(n))
        m = read()
        body = json.dumps({"id": m["id"], "result": {"auto": {"tiers": []}, "models": [
            {"id": "gpt-x", "name": "GPT X", "supportedReasoningEfforts": ["low", "high"], "billing": {"multiplier": 2}},
            {"id": "off", "name": "Off", "policy": {"state": "disabled"}}]}}).encode()
        sys.stdout.buffer.write(b"Content-Length: %d\\r\\n\\r\\n" % len(body) + body)
        sys.stdout.flush()
    """), encoding="utf-8")
    got = await CopilotProvider([sys.executable, str(f)]).models()
    assert [(m["id"], m["efforts"], m["description"]) for m in got] == [
        ("auto", [], "Copilot picks the model"), ("gpt-x", ["low", "high"], "2x cost")]
