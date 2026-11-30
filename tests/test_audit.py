from workbench.audit import audit_lines
from workbench.store import Event

STEPS = [
    {"id": "a", "no": "01", "name": "A", "type": "agent", "agent": "claude-code", "on_send_back": None},
    {"id": "g", "no": "02", "name": "G", "type": "gate", "agent": None, "on_send_back": "a"},
    {"id": "b", "no": "03", "name": "B", "type": "agent", "agent": "claude-code", "on_send_back": None},
]


def evs(*items):
    """(kind, step_id, data, actor) tuples into Events with rising seq and ts."""
    return [Event(1, i, 100.0 + i, (it[3:] or ("workbench",))[0], it[0], it[1], it[2]) for i, it in enumerate(items, 1)]


def lines(*items):
    return [{k: v for k, v in x.items() if k != "ts"} for x in audit_lines(evs(*items), STEPS)]


def test_gate_answers_carry_notes():
    got = lines(("ask", "g", {"ask_id": "1", "kind": "gate", "payload": {}}),
                ("answer", "g", {"ask_id": "1", "decision": "approve", "note": "lgtm"}, "you"),
                ("ask", "g", {"ask_id": "2", "kind": "gate", "payload": {}}),
                ("answer", "g", {"ask_id": "2", "decision": "send_back", "note": None}, "you"))
    assert got == [
        {"cls": "sys", "who": "Workbench", "text": "02 G is waiting for you", "note": None},
        {"cls": "you", "who": "You", "text": "Approved 02 G", "note": "lgtm"},
        {"cls": "sys", "who": "Workbench", "text": "02 G is waiting for you", "note": None},
        {"cls": "you", "who": "You", "text": "Sent 02 G back to 01 A", "note": None}]


def test_permission_lines():
    p = {"tool": "Bash", "input": {"command": "mvn -q test"}, "rule": None}
    got = [x["text"] for x in lines(
        ("ask", "a", {"ask_id": "1", "kind": "permission", "payload": p}),
        ("answer", "a", {"ask_id": "1", "decision": "allow_once", "note": None}, "you"),
        ("ask", "a", {"ask_id": "2", "kind": "permission", "payload": p}),
        ("answer", "a", {"ask_id": "2", "decision": "always", "note": None}, "you"),
        ("ask", "a", {"ask_id": "3", "kind": "permission", "payload": {"tool": "Edit", "input": {}}}),
        ("answer", "a", {"ask_id": "3", "decision": "deny", "note": None}, "you"))]
    assert got == ["01 A asked to run mvn -q test", "Allowed once: mvn -q test (01 A)",
                   "01 A asked to run mvn -q test", "Allowed mvn for this project (01 A)",
                   "01 A asked to use Edit", "Didn't allow Edit (01 A)"]


def test_check_failed_and_budget_lines():
    got = [x["text"] for x in lines(
        ("ask", "b", {"ask_id": "1", "kind": "check_failed", "payload": {}}),
        ("answer", "b", {"ask_id": "1", "decision": "retry", "note": None}, "you"),
        ("answer", "b", {"ask_id": "1", "decision": "stop", "note": None}, "you"),
        ("ask", None, {"ask_id": "2", "kind": "budget", "payload": {"budget_usd": 5.0}}),
        ("answer", None, {"ask_id": "2", "decision": "raise", "note": None}, "you"),
        ("answer", None, {"ask_id": "2", "decision": "stop", "note": None}, "you"))]
    assert got == ["Retried 03 B", "Stopped the run at 03 B", "The run has used its $5.00 budget",
                   "Allowed $5.00 more", "Stopped the run at its budget"]


def test_skips_noise_and_workbench_answers():
    assert lines(("tool", "a", {}), ("text", "a", {"text": "x"}), ("thinking", "a", {}), ("usage", "a", {"usd": 1}),
                 ("session", "a", {}), ("run_status", None, {"status": "queued"}),
                 ("run_status", None, {"status": "waiting"}), ("run_status", None, {"status": "running"}),
                 ("ask", "a", {"ask_id": "1", "kind": "check_failed", "payload": {}}),
                 ("answer", "a", {"ask_id": "1", "decision": "expired", "note": None})) == []


def test_step_and_message_lines():
    got = lines(("run_started", None, {"pipeline_file": ".claude/pipelines/p.yaml"}),
                ("step_status", "a", {"status": "run"}), ("step_status", "a", {"status": "done"}),
                ("step_status", "g", {"status": "done"}), ("step_status", "zz", {"status": "failed"}),
                ("message", "a", {"text": "use tabs"}, "you"),
                ("reply", "a", {"text": "x" * 300}, "agent"), ("error", None, {"message": "boom"}),
                ("resumed", "a", {"from": "a"}, "you"))
    assert [(x["cls"], x["who"], x["text"][:30]) for x in got] == [
        ("sys", "Workbench", "Run started from p.yaml"), ("agent", "Claude Code", "01 A finished"),
        ("bad", "Workbench", "zz failed"), ("you", "You", "use tabs (01 A)"), ("agent", "Claude Code", "x" * 30),
        ("bad", "Workbench", "boom"), ("you", "You", "Resumed the run from 01 A")]
    assert len(got[4]["text"]) == 200


def test_check_step_passes():
    steps = [{"id": "c", "no": "01", "name": "C", "type": "check", "agent": None, "on_send_back": None}]
    [x] = audit_lines(evs(("step_status", "c", {"status": "done"})), steps)
    assert (x["cls"], x["who"], x["text"]) == ("sys", "Workbench", "01 C passed")


def test_run_status_lines():
    got = [x["text"] for x in lines(
        ("run_status", None, {"status": "paused"}), ("run_status", None, {"status": "running"}),
        ("step_status", "b", {"status": "failed"}), ("run_status", None, {"status": "failed"}),
        ("run_status", None, {"status": "done"}), ("run_status", None, {"status": "stopped"}))]
    assert got == ["Run paused", "Run resumed", "03 B failed", "Run failed at 03 B", "Run finished", "Run stopped"]
    assert [x["text"] for x in lines(("run_status", None, {"status": "failed"}))] == ["Run failed"]


def test_resume_straight_into_waiting_still_says_resumed():
    got = [x["text"] for x in lines(("run_status", None, {"status": "paused"}), ("run_status", None, {"status": "waiting"}))]
    assert got == ["Run paused", "Run resumed"]


def test_folder_lines():
    p = {"path": "../fe", "name": "fe", "write": False, "tool": "Read", "source": "Added by you", "quote": None}
    got = lines(("ask", "a", {"ask_id": "1", "kind": "folder", "payload": p}),
                ("answer", "a", {"ask_id": "1", "decision": "always", "note": None}, "you"),
                ("ask", "b", {"ask_id": "2", "kind": "folder", "payload": {**p, "write": True}}),
                ("answer", "b", {"ask_id": "2", "decision": "deny", "note": None}, "you"))
    assert [x["text"] for x in got] == ["01 A asked to read ../fe", "Always allow ../fe, read only (01 A)",
                                        "03 B asked to change files in ../fe", "Didn't allow ../fe (03 B)"]


def test_input_and_question_audit_lines():
    got = [x["text"] for x in lines(
        ("ask", "a", {"ask_id": "1", "kind": "input", "payload": {"fields": [], "values": {}}}),
        ("answer", "a", {"ask_id": "1", "decision": "submit", "note": None, "values": {"depth": "Low"}}, "you"),
        ("ask", "b", {"ask_id": "2", "kind": "question", "payload": {"questions": []}}),
        ("answer", "b", {"ask_id": "2", "decision": "answer", "note": None,
                         "values": {"Colour?": "Red, Blue", "Size?": "L"}}, "you"),
        ("ask", "b", {"ask_id": "3", "kind": "question", "payload": {"questions": []}}),
        ("answer", "b", {"ask_id": "3", "decision": "skip", "note": None, "values": None}, "you"))]
    assert got == ["01 A is waiting for your input", "Filled in 01 A", "03 B asked you a question",
                   "Answered 03 B: Colour?: Red, Blue; Size?: L", "03 B asked you a question",
                   "Skipped the question (03 B)"]
