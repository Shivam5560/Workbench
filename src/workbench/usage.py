"""Tokens and cost, one row per model and rate.

A row is {model, input, cached, write, output, usd, rates}: token counts by kind (input = not served from or written
to the cache), the dollars for them (None: unknown) and the USD per 1M tokens behind them ({input, cached, write,
output}, or None). Where the money comes from:
- Claude Code reports the dollars itself; the rates below only explain them, and are dropped if they don't add up.
- GitHub Copilot records the rate it billed for every request.
- Codex reports tokens only, so they are priced at OpenAI's list rates. <app home>/prices.json overrides or adds a
  model: {"model-id": {"short": [input, cached, write, output], "long": [...]}} ("long" is optional).
Rates: platform.claude.com/docs/en/about-claude/pricing and developers.openai.com/api/docs/pricing, 2026-12-01."""
from __future__ import annotations

import json
import re

from workbench.paths import app_home

KINDS = ("input", "cached", "write", "output")
OPENAI_LONG = 272_000  # a request with more input tokens than this is billed at the long rate
# model: (short, long) rates as (input, cached input, cache write, output)
OPENAI = {
    "gpt-6.2-astra": ((8, .4, 10, 40), (16, .8, 20, 60)),
    "gpt-6.2-sol": ((2, .1, 2.5, 10), (4, .2, 5, 15)),
    "gpt-6.1-sol": ((2, .1, 2.5, 10), (4, .2, 5, 15)),
    "gpt-6.1-terra": ((1, .05, 1.25, 5), (2, .1, 2.5, 7.5)),
    "gpt-6-astra": ((10, 1, 12.5, 50), (20, 2, 25, 75)),
    "gpt-6-sol": ((2, .2, 2.5, 10), (4, .4, 5, 15)),
    "gpt-6-luna": ((.1, .01, .125, .5), (.2, .02, .25, .75)),
    "gpt-5.6-sol": ((4, .4, 5, 20), (8, .8, 10, 30)),
    "gpt-5.6-terra": ((2, .2, 2.5, 12), (4, .4, 5, 18)),
    "gpt-5.6-luna": ((.2, .02, .25, 1.2), (.4, .04, .5, 1.8)),
    "gpt-5.5": ((5, .5, 5, 30), (10, 1, 10, 45)),
    "gpt-5.4": ((2.5, .25, 2.5, 15), (5, .5, 5, 22.5)),
    "gpt-5.3-codex": ((1.75, .175, 1.75, 14), None),
}
# model: (input, cache read, 5-minute cache write, 1-hour cache write, output)
CLAUDE = {
    "claude-fable-5-2": (8, .2, 10, 16, 40), "claude-fable-5-1": (10, .25, 12.5, 20, 50),
    "claude-fable-5": (10, 1, 12.5, 20, 50), "claude-opus-5-5": (4, .2, 5, 8, 20),
    "claude-opus-5": (5, .5, 6.25, 10, 25), "claude-opus-4-8": (5, .5, 6.25, 10, 25),
    "claude-opus-4-7": (5, .5, 6.25, 10, 25), "claude-opus-4-6": (5, .5, 6.25, 10, 25),
    "claude-sonnet-5-5": (2, .1, 2.5, 4, 10), "claude-sonnet-5": (2, .2, 2.5, 4, 10),
    "claude-sonnet-4-6": (3, .3, 3.75, 6, 15), "claude-haiku-5-5": (.1, .01, .125, .2, .5),
    "claude-haiku-4-5": (1, .1, 1.25, 2, 5),
}


def row(model: str, input: int, cached: int, write: int, output: int, usd: float | None, rates=None) -> dict:
    return {"model": model, "input": input, "cached": cached, "write": write, "output": output, "usd": usd,
            "rates": None if rates is None else dict(zip(KINDS, rates))}


def cost(r: dict, rates) -> float:
    return sum(r[k] * rate for k, rate in zip(KINDS, rates)) / 1e6


def totals(rows: list[dict]) -> tuple[float, int]:
    """(dollars, tokens of every kind)."""
    return sum(r["usd"] or 0.0 for r in rows), sum(r[k] for r in rows for k in KINDS)


def merge(rows: list[dict]) -> list[dict]:
    """Adds up rows of the same model. Rates stay only where every row had the same: Claude's cache-write rate
    blends 5-minute and 1-hour writes, so it differs from call to call."""
    out: dict[str, dict] = {}
    for r in rows:
        have = out.get(r["model"])
        if have is None:
            out[r["model"]] = dict(r)
            continue
        if have["rates"] != r["rates"]:
            have["rates"] = None
        for k in KINDS:
            have[k] += r[k]
        have["usd"] = None if have["usd"] is None or r["usd"] is None else have["usd"] + r["usd"]
    return list(out.values())


def subtract(now: list[dict], before: list[dict]) -> list[dict]:
    """This call's share of a session-so-far report. If any count went down, the report wasn't cumulative."""
    prior = {r["model"]: r for r in before}
    out = []
    for r in now:
        p = prior.get(r["model"])
        if p is None:
            out.append(r)
            continue
        if any(r[k] < p[k] for k in KINDS):
            return now
        d = {**r, **{k: r[k] - p[k] for k in KINDS}}
        d["usd"] = None if r["usd"] is None else max(r["usd"] - (p["usd"] or 0.0), 0.0)
        if any(d[k] for k in KINDS) or d["usd"]:
            out.append(d)
    return out


def merge_context(a: dict | None, b: dict) -> dict:
    """Two context reports of one step ({calls, first, peak, largest}): the earlier first call, the higher peak."""
    if a is None:
        return b
    return {"calls": a["calls"] + b["calls"], "first": a["first"], "peak": max(a["peak"], b["peak"]),
            "largest": sorted(a["largest"] + b["largest"], key=lambda x: -x["chars"])[:5]}


def openai_rates(model: str, request_input: int):
    """The list rates for one request, or None for a model with no price."""
    table = dict(OPENAI)
    try:
        own = json.loads((app_home() / "prices.json").read_text(encoding="utf-8"))
        table.update({m: (tuple(v["short"]), tuple(v["long"]) if v.get("long") else None) for m, v in own.items()})
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass  # a broken override file must not fail a step; the built-in prices still apply
    found = table.get(model)
    if found is None:
        return None
    short, long = found
    return long if long and request_input > OPENAI_LONG else short


def claude_rates(model: str, write_5m: int, write_1h: int):
    found = CLAUDE.get(re.sub(r"(-\d{8})?(\[1m\])?$", "", model))
    if found is None:
        return None
    inp, read, w5, w1, out = found
    n = write_5m + write_1h
    return inp, read, round((write_5m * w5 + write_1h * w1) / n, 6) if n else w5, out
