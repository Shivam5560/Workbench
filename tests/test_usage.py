import json

from workbench import usage as U
from workbench.providers.claude import result_to_step
from workbench.providers.codex import codex_usage
from workbench.providers.copilot import copilot_usage


def pick(row):
    return {k: row[k] for k in ("model", "input", "cached", "write", "output")}


def test_totals_count_every_token_kind_and_skip_unknown_cost():
    rows = [U.row("a", 10, 20, 30, 40, 0.5), U.row("b", 1, 0, 0, 0, None)]
    assert U.totals(rows) == (0.5, 101)


def test_subtract_gives_this_calls_share_of_a_cumulative_report():
    before = [U.row("m", 2, 0, 100, 4, 0.25)]
    now = [U.row("m", 4, 50, 100, 8, 0.40), U.row("side", 1, 0, 0, 1, 0.01)]
    got = U.subtract(now, before)
    assert [pick(r) for r in got] == [{"model": "m", "input": 2, "cached": 50, "write": 0, "output": 4},
                                      {"model": "side", "input": 1, "cached": 0, "write": 0, "output": 1}]
    assert round(got[0]["usd"], 6) == 0.15
    assert U.subtract(now, now) == []
    smaller = [U.row("m", 1, 0, 0, 1, 0.01)]  # a CLI that reports per call, not per session: take it as it is
    assert U.subtract(smaller, before) == smaller


def test_claude_rows_carry_list_rates_only_when_they_add_up():
    mu = {"claude-haiku-5-5": {"inputTokens": 2, "outputTokens": 4, "cacheReadInputTokens": 0,
                               "cacheCreationInputTokens": 32006, "cacheCreationEphemeral5mInputTokens": 0,
                               "cacheCreationEphemeral1hInputTokens": 32006, "costUSD": 0.0064034,
                               "canonicalModel": "claude-haiku-5-5"}}

    class M:
        is_error, result, subtype, num_turns, session_id = False, "ok", "success", 1, "s"
        total_cost_usd, usage, model_usage = 0.0064034, {}, mu

    r = result_to_step(M, "ok")
    assert r.cumulative and (r.cost_usd, r.tokens) == (0.0064034, 32012)
    assert r.usage[0]["rates"] == {"input": 0.1, "cached": 0.01, "write": 0.2, "output": 0.5}
    mu["claude-haiku-5-5"]["costUSD"] = 0.02  # long-context or fast pricing: the list rates don't explain it
    assert result_to_step(M, "ok").usage[0]["rates"] is None


def codex_log(tmp_path, calls):
    """A Codex session log: (model, running totals) per request."""
    f = tmp_path / "sessions" / "2026" / "12" / "01" / "rollout-x-th-1.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as h:
        for model, (i, c, o) in calls:
            h.write(json.dumps({"type": "turn_context", "payload": {"model": model}}) + "\n")
            info = {"total_token_usage": {"input_tokens": i, "cached_input_tokens": c, "output_tokens": o}}
            h.write(json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": info}}) + "\n")
    return f


def test_codex_prices_only_the_requests_this_call_added(tmp_path):
    f = codex_log(tmp_path, [("gpt-6-luna", (1000, 400, 100))])
    offset = f.stat().st_size
    codex_log(tmp_path, [("gpt-6-luna", (3000, 1400, 300)), ("gpt-6-luna", (3000, 1400, 300))])  # a repeat
    rows = codex_usage(f, offset, None)
    assert [pick(r) for r in rows] == [{"model": "gpt-6-luna", "input": 1000, "cached": 1000, "write": 0, "output": 200}]
    assert rows[0]["rates"] == {"input": 0.1, "cached": 0.01, "write": 0.125, "output": 0.5}
    assert round(rows[0]["usd"], 9) == round((1000 * 0.1 + 1000 * 0.01 + 200 * 0.5) / 1e6, 9)


def test_codex_long_requests_use_the_long_rate_and_unknown_models_have_no_cost(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKBENCH_HOME", str(tmp_path / "home"))
    f = codex_log(tmp_path, [("gpt-6-luna", (300_000, 0, 10)), ("gpt-new", (300_100, 0, 20))])
    long, unknown = codex_usage(f, 0, None)
    assert long["rates"]["input"] == 0.2 and unknown["usd"] is None and unknown["rates"] is None
    (tmp_path / "home" / "prices.json").write_text(json.dumps({"gpt-new": {"short": [1, 0.1, 1, 2]}}))
    assert codex_usage(f, 0, None)[1]["rates"] == {"input": 1, "cached": 0.1, "write": 1, "output": 2}


def test_copilot_rows_use_the_rates_copilot_billed(tmp_path):
    def record(inp, cached, out):
        kinds = [("input", inp, 10_000_000_000), ("cache_read", cached, 1_000_000_000), ("cache_write", 0, 0),
                 ("output", out, 50_000_000_000)]
        details = [{"tokenType": k, "tokenCount": n, "costPerBatch": c, "batchSize": 1_000_000, "model": "mai"}
                   for k, n, c in kinds]
        return json.dumps({"type": "session.usage_record", "data": {"usage": {"model": "mai", "copilotUsage": {
            "tokenDetails": details}}}}) + "\n"

    f = tmp_path / "events.jsonl"
    f.write_text(record(999, 999, 999), encoding="utf-8")
    offset = f.stat().st_size
    with f.open("a", encoding="utf-8") as h:
        h.write(record(40000, 50000, 300) + record(996, 9904, 85))
    rows = copilot_usage(f, offset)
    assert [pick(r) for r in rows] == [{"model": "mai", "input": 40996, "cached": 59904, "write": 0, "output": 385}]
    assert rows[0]["rates"] == {"input": 0.1, "cached": 0.01, "write": 0.0, "output": 0.5}
    assert round(rows[0]["usd"], 9) == 0.00489114  # Copilot's own totalNanoAiu for these counts, at $0.01 a credit
    assert copilot_usage(tmp_path / "missing.jsonl", 0) == []


def test_merge_clubs_one_model_whatever_its_rates():
    a = U.row("claude-opus-5-5", 10, 100, 5, 2, 0.10, (4, .2, 5, 20))
    b = U.row("claude-opus-5-5", 20, 200, 5, 3, 0.20, (4, .2, 6.1, 20))
    [m] = U.merge([a, b])
    assert (m["input"], m["cached"], m["write"], m["output"]) == (30, 300, 10, 5)
    assert m["usd"] == __import__('pytest').approx(0.30) and m["rates"] is None
    [same] = U.merge([a, dict(a)])
    assert same["rates"] == a["rates"]


def test_limits_keep_claude_windows_and_explain_a_used_up_limit(tmp_path, monkeypatch):
    from workbench import limits
    monkeypatch.setattr(limits, "_file", lambda: tmp_path / "limits.json")
    limits.note_claude({"status": "rejected", "unifiedWindows": {
        "five_hour": {"utilization": 1.0, "resetsAt": 1796139000, "status": "rejected"},
        "seven_day": {"utilization": 0.26, "resetsAt": 1796662800, "status": "allowed"}}})
    snap = limits.claude()
    assert [(w["name"], w["used"]) for w in snap["windows"]] == [("5-hour", 1.0), ("Weekly", 0.26)]
    msg = limits.explain("claude-code", "usage limit reached")
    assert msg.startswith("Claude Code's 5-hour limit is used up. It resets ") and msg.endswith("(usage limit reached)")
    assert limits.explain("github-copilot", "boom") == "boom"


def test_limits_read_codex_from_its_newest_log(tmp_path, monkeypatch):
    from workbench import limits
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    d = tmp_path / "sessions/2026/12/01"
    d.mkdir(parents=True)
    rl = {"primary": {"used_percent": 4.0, "window_minutes": 300, "resets_at": 1},
          "secondary": {"used_percent": 100.0, "window_minutes": 10080, "resets_at": 2}, "plan_type": "plus"}
    (d / "rollout-x.jsonl").write_text(json.dumps({"payload": {"type": "token_count", "rate_limits": rl}}) + "\n")
    got = limits.codex()
    assert [(w["name"], w["used"], w["status"]) for w in got["windows"]] == [
        ("5-hour", 0.04, "allowed"), ("Weekly", 1.0, "rejected")]


def test_limits_count_copilot_premium_requests_this_month(tmp_path, monkeypatch):
    from workbench import limits
    monkeypatch.setenv("COPILOT_HOME", str(tmp_path))
    for sid, reqs in (("a", 1.0), ("b", 2.5)):
        d = tmp_path / "session-state" / sid
        d.mkdir(parents=True)
        (d / "events.jsonl").write_text(json.dumps({"type": "session.shutdown", "data": {"accountingSnapshot": {
            "totalPremiumRequestCost": reqs, "totalNanoAiu": 1e9}}}) + "\n")
    w = limits.copilot()["windows"][0]
    assert (w["count"], w["credits"]) == (3.5, 2.0)
    assert "premium requests look used up" in limits.explain("github-copilot", "Quota exceeded")
    assert limits.explain("github-copilot", "network down") == "network down"
