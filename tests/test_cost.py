from workbench import cost
from workbench.store import Store


def usage(sid, first, write, usd=1.0, chars=None):
    return {"usd": usd, "session": sid, "models": [{"model": "claude-sonnet-5-5", "input": 1, "cached": 100,
            "write": write, "output": 10, "rates": {"write": 4.0}}],
            "context": {"calls": 3, "first": first, "peak": first, "largest": chars or []}}


def test_report_counts_rounds_decisions_rewrites_and_images(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("WORKBENCH_HOME", str(tmp_path))
    s = Store(tmp_path)
    rid = s.create_run(tmp_path, "p.yaml", "t", "k", None, 5.0)
    ev = lambda step, kind, data: s.append_event(rid, "agent", kind, step, data)
    ev("a", "step_status", {"status": "run"})
    ev("a", "usage", usage("dec", 10_000, 0, usd=0.5))  # a skip decision: its session is never the step's
    ev("a", "session", {"session_id": "s1"})
    ev("a", "step_status", {"status": "ask"})
    ev("a", "step_status", {"status": "run"})  # going on after a question: the same round
    ev("a", "tool", {"name": "Read", "target": "x.py"})
    ev("a", "usage", usage("s1", 40_000, 40_000, chars=[{"name": "Read", "target": "shot.png", "chars": 400_000}]))
    ev("b", "session", {"session_id": "s2"})
    ev("b", "tool", {"name": "Read", "target": "x.py"})
    ev("b", "usage", usage("s2", 30_000, 30_000))
    ev("a", "step_status", {"status": "run"})  # sent back: round 2, its session resumed with a cold cache
    ev("a", "usage", usage("s1", 200_000, 190_000))
    assert cost.main([str(rid)]) == 0
    out = capsys.readouterr().out
    a = next(line for line in out.splitlines() if line.startswith("a "))
    assert a.split()[1:4] == ["2.00", "57%", "2"]  # $2 of $3.50, 2 rounds
    assert "skip decisions          0.50" in out
    assert "resumed session s1 at 200k after its cache expired; writing that again cost about $0.80" in out
    assert "Read again in another session: 1" in out and "  2 sessions  x.py" in out
    assert " image  Read  shot.png" in out
