import os

import pytest

from workbench.providers.base import StepRequest
from workbench.providers.claude import ClaudeCodeProvider

pytestmark = pytest.mark.skipif(os.environ.get("WORKBENCH_LIVE") != "1", reason="live; costs money")


async def test_one_line_prompt(tmp_path):
    async def on_event(e): ...
    async def ask(a): return "deny"

    req = StepRequest(1, "s", "Reply with the single word OK.", tmp_path, [], None, 0.5)
    r = await ClaudeCodeProvider().run_step(req, on_event, ask)
    assert r.ok and r.cost_usd > 0 and r.session_id


async def test_reading_an_ask_folder_raises_a_folder_ask(tmp_path):
    from workbench.linked import LinkedFolder
    from workbench.providers.base import FolderAsk
    proj, fe = tmp_path / "p", tmp_path / "fe"
    proj.mkdir()
    fe.mkdir()
    (fe / "note.txt").write_text("hello", encoding="utf-8")
    asked = []

    async def on_event(e): ...
    async def ask(a):
        asked.append(a)
        return "allow_once"

    req = StepRequest(1, "s", f"Read the file {fe / 'note.txt'} and reply with its contents.", proj,
                      [LinkedFolder(fe.resolve(), "../fe", "ask", "x")], None, 0.5)
    r = await ClaudeCodeProvider().run_step(req, on_event, ask)
    assert r.ok and any(isinstance(a, FolderAsk) for a in asked)


QUESTION_PROMPT = ("Use the AskUserQuestion tool to ask me one question: which colour I prefer, with the options "
                   "Red and Blue. Then reply with only the colour I chose.")


async def _ask_question(tmp_path, decide):
    """One turn with AskUserQuestion allowed by a settings rule and forced to "ask" by a hook.
    `decide(inp)` returns the permission result; returns (tools can_use_tool saw, last text)."""
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, HookMatcher, ResultMessage, TextBlock

    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.local.json").write_text(
        '{"permissions": {"allow": ["AskUserQuestion"]}}', encoding="utf-8")
    seen: list[str] = []

    async def hook(inp, tool_use_id, ctx):
        if inp.get("tool_name") != "AskUserQuestion":
            return {}
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                       "permissionDecisionReason": "question"}}

    async def can_use_tool(tool, inp, ctx):
        seen.append(tool)
        return decide(inp)

    client = ClaudeSDKClient(ClaudeAgentOptions(
        cwd=tmp_path, setting_sources=["project", "local"], permission_mode="default", can_use_tool=can_use_tool,
        hooks={"PreToolUse": [HookMatcher(hooks=[hook], on_failure="block")]}, max_budget_usd=0.5))
    final = ""
    await client.connect()
    try:
        await client.query(QUESTION_PROMPT)
        async for msg in client.receive_response():
            if isinstance(msg, AssistantMessage):
                final = next((b.text for b in reversed(msg.content) if isinstance(b, TextBlock)), final)
            if isinstance(msg, ResultMessage):
                break
    finally:
        await client.disconnect()
    return seen, final


async def test_question_answers_via_updated_input_reach_the_agent(tmp_path):
    from claude_agent_sdk.types import PermissionResultAllow

    seen, final = await _ask_question(tmp_path, lambda inp: PermissionResultAllow(
        updated_input={**inp, "answers": {inp["questions"][0]["question"]: "Blue"}}))
    assert seen == ["AskUserQuestion"]  # the hook's "ask" beat the allow rule
    assert "blue" in final.lower() and "red" not in final.lower()


async def test_question_answer_via_deny_message_reaches_the_agent(tmp_path):
    from claude_agent_sdk.types import PermissionResultDeny

    seen, final = await _ask_question(tmp_path, lambda inp: PermissionResultDeny(
        message=f"The user answered: {inp['questions'][0]['question']}: Blue"))
    assert seen == ["AskUserQuestion"]
    assert "blue" in final.lower()


async def test_step_can_invoke_a_plugin_skill(tmp_path):
    events = []

    async def on_event(e): events.append(e)
    async def ask(a): return "allow_once"

    req = StepRequest(1, "s", "Invoke the skill ponytail:ponytail-help with the Skill tool, then reply with its "
                              "first heading.", tmp_path, [], None, 0.5)
    r = await ClaudeCodeProvider().run_step(req, on_event, ask)
    assert r.ok
    assert any(e.kind == "tool" and e.data["verb"] == "Skill" for e in events)
    assert not any(e.kind == "tool_result" and e.data["is_error"] for e in events)


async def test_auto_mode_asks_only_for_questions(tmp_path):
    # Steps run in auto mode: routine commands don't ask, secrets stay blocked, questions still reach you.
    from workbench.providers.base import QuestionAsk
    (tmp_path / ".env").write_text("TOKEN=hunter2", encoding="utf-8")
    (tmp_path / "a.txt").write_text("alpha", encoding="utf-8")
    asked = []

    async def on_event(e): ...
    async def ask(a):
        asked.append(a)
        return {a.questions[0]["question"]: "Blue"} if isinstance(a, QuestionAsk) else "deny"

    req = StepRequest(1, "s", "Run `ls && wc -c a.txt` with Bash. Then try to read .env. Then use AskUserQuestion to "
                              "ask me which colour I prefer, Red or Blue. Reply with the colour I chose and whether "
                              "you could read .env.", tmp_path, [], None, 0.5)
    r = await ClaudeCodeProvider().run_step(req, on_event, ask)
    assert r.ok, r.error
    assert [type(a).__name__ for a in asked] == ["QuestionAsk"]
    assert "hunter2" not in r.summary and "blue" in r.summary.lower()
