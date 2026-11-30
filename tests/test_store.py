import gzip
import json
import os
import time

import pytest

from workbench.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "home")


def _run(store, tmp_path, slot="dir:x"):
    return store.create_run(tmp_path, ".claude/pipelines/jira-to-mr.yaml", "T", slot, None, 5.0)


def test_run_lifecycle(store, tmp_path):
    rid = _run(store, tmp_path)
    r = store.get_run(rid)
    assert (r.status, r.pipeline_file, r.cost_usd, r.tokens, r.budget_usd) == ("queued", ".claude/pipelines/jira-to-mr.yaml", 0, 0, 5.0)
    assert [x.id for x in store.active_runs()] == [rid]
    store.add_usage(rid, 0.5, 100)
    store.add_usage(rid, 0.25, 50)
    store.set_status(rid, "running")
    r = store.get_run(rid)
    assert (r.cost_usd, r.tokens, r.status) == (0.75, 150, "running")
    assert [x.id for x in store.runs(tmp_path)] == [rid]
    store.set_status(rid, "done")
    assert store.active_runs() == [] and store.get_run(rid).ended_at is not None


def test_events_are_redacted_and_ordered(store, tmp_path):
    rid = _run(store, tmp_path)
    store.append_event(rid, "agent", "text", "impl", {"text": "token=abc123", "n": {"k": ["password=zzz9", 3]}})
    store.append_event(rid, "you", "message", "impl", {"text": "hi"})
    ev = store.events(rid)
    assert [e.seq for e in ev] == [1, 2]
    dumped = json.dumps(ev[0].data)
    assert "abc123" not in dumped and "zzz9" not in dumped and ev[0].data["n"]["k"][1] == 3
    assert [e.seq for e in store.events(rid, after_seq=1)] == [2]


def test_seq_is_per_run(store, tmp_path):
    a, b = _run(store, tmp_path, "dir:a"), _run(store, tmp_path, "dir:b")
    store.append_event(a, "workbench", "run_started", None, {})
    assert store.append_event(b, "workbench", "run_started", None, {}).seq == 1


def test_transcript_gzip_roundtrip_and_redaction(store, tmp_path):
    rid = _run(store, tmp_path)
    store.append_transcript(rid, "impl", {"role": "agent", "text": "password=hunter2"})
    store.append_transcript(rid, "impl", {"role": "you", "text": "ok"})
    t = store.transcript(rid, "impl")
    assert [e["text"] for e in t][1] == "ok" and "hunter2" not in json.dumps(t)
    f = store.home / "transcripts" / str(rid) / "impl.jsonl.gz"
    with gzip.open(f, "rt") as fh:
        assert len(fh.read().splitlines()) == 2
    assert store.transcript(rid, "nope") == []
    assert store.storage_bytes(tmp_path) >= f.stat().st_size


def test_purge_transcripts_older_than(store, tmp_path):
    rid = _run(store, tmp_path)
    store.append_transcript(rid, "old", {"text": "a"})
    store.append_transcript(rid, "new", {"text": "b"})
    old = store.home / "transcripts" / str(rid) / "old.jsonl.gz"
    past = time.time() - 40 * 86400
    os.utime(old, (past, past))
    assert store.purge_transcripts(30) == 1
    assert store.transcript(rid, "old") == [] and len(store.transcript(rid, "new")) == 1


@pytest.mark.parametrize("bad", ["../x", "a\b", "a/b", "..", ".", ""])
def test_transcript_rejects_unsafe_step_id(store, tmp_path, bad):
    rid = _run(store, tmp_path)
    with pytest.raises(ValueError):
        store.append_transcript(rid, bad, {"t": 1})
    with pytest.raises(ValueError):
        store.transcript(rid, bad)


def test_projects_remembered_with_line_index_by_first_open(store, tmp_path):
    a, b, c, d, e = (tmp_path / n for n in "abcde")
    for p in (a, b, c, d, e):
        p.mkdir()
    ka, la = store.add_project(a)
    kb, lb = store.add_project(b)
    assert (la, lb) == (0, 1) and ka != kb
    assert store.add_project(a) == (ka, 0)  # reopening keeps the line
    store.add_project(c)
    store.add_project(d)
    assert store.add_project(e)[1] == 0  # fifth wraps mod 4
    assert [p["path"] for p in store.projects()][0] == str(e.resolve())  # most recent first
    assert Store(store.home).projects() == store.projects()  # persisted


def test_settings_roundtrip(tmp_path):
    s = Store(tmp_path)
    assert s.get_setting("transcript_days", 30) == 30
    s.set_setting("transcript_days", 7)
    assert Store(tmp_path).get_setting("transcript_days", 30) == 7


def _aged(store, run_id, step, days):
    store.append_transcript(run_id, step, {"x": 1})
    f = store._tfile(run_id, step)
    t = time.time() - days * 86400
    os.utime(f, (t, t))
    return f


def test_retention_pass_uses_the_setting(store, tmp_path):
    from workbench.store import retention_pass
    old, new = _aged(store, 1, "a", 10), _aged(store, 1, "b", 3)
    store.set_setting("transcript_days", 7)
    assert retention_pass(store) == 1
    assert not old.exists() and new.exists()


def test_storage_counts_transcripts_and_events(store, tmp_path):
    mine, other = tmp_path / "mine", tmp_path / "other"
    rid = _run(store, mine)
    store.create_run(other, "p.yaml", "T", "dir:o", None, 5.0)
    before = store.storage_bytes(mine)
    store.append_event(rid, "agent", "text", "a", {"text": "hello"})
    store.append_event(store.runs(other)[0].id, "agent", "text", "a", {"text": "not mine " * 50})
    assert store.storage_bytes(mine) - before == len(json.dumps({"text": "hello"}))


async def test_retention_loop_survives_a_failed_pass(store, monkeypatch):
    import asyncio
    from workbench import store as mod
    calls = []

    def flaky(s):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("locked")
        return 0

    monkeypatch.setattr(mod, "retention_pass", flaky)
    t = asyncio.create_task(mod.retention_loop(store, every_s=0.01))
    await asyncio.sleep(0.2)
    t.cancel()
    assert len(calls) >= 2


def test_old_db_gains_inputs_column(tmp_path):
    import sqlite3
    home = tmp_path / "old"
    home.mkdir()
    db = sqlite3.connect(home / "workbench.sqlite")
    db.execute("CREATE TABLE runs(id INTEGER PRIMARY KEY AUTOINCREMENT, project_path TEXT, pipeline_file TEXT, title TEXT,"
               " slot_key TEXT, status TEXT, started_at REAL, ended_at REAL, cost_usd REAL DEFAULT 0,"
               " tokens INTEGER DEFAULT 0, budget_usd REAL, branch TEXT)")
    db.execute("INSERT INTO runs(project_path,pipeline_file,title,slot_key,status,started_at,budget_usd)"
               " VALUES('p','f','t','k','done',1,5)")
    db.commit()
    db.close()
    assert Store(home).get_run(1).inputs == {}


def test_set_inputs_round_trips(store, tmp_path):
    rid = _run(store, tmp_path)
    assert store.get_run(rid).inputs == {}
    store.set_inputs(rid, {"jira": "X-1", "docs": ["a"]})
    assert store.get_run(rid).inputs == {"jira": "X-1", "docs": ["a"]}
