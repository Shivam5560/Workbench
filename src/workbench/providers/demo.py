"""Scripted transcript for demo mode (WORKBENCH_FAKE=1), keyed by the step ids of the jira-to-mr fixture.

Lines come from the prototype's transcript pool (docs/spec/design/line-map.html)."""
from pathlib import Path

from workbench.linked import LinkedFolder
from workbench.providers.base import AgentEvent, FolderAsk, PermissionAsk, StepResult


def _tool(verb: str, target: str, meta: str | None = None, diff: list[int] | None = None) -> AgentEvent:
    return AgentEvent("tool", {"verb": verb, "target": target, "meta": meta, "diff": diff})


def _think(text: str) -> AgentEvent:
    return AgentEvent("thinking", {"text": text})


def _done(step: str, usd: float, tokens: int, summary: str) -> StepResult:
    return StepResult(True, f"demo-{step}", usd, tokens, summary)


DEMO_SCRIPT: dict[str, list] = {
    "fetch-ticket": [
        _tool("Called", "jira_read BRK-1482", "Jira MCP server"),
        _tool("Saved", "work/BRK-1482/ticket.md", None, [61, 0]),
        _tool("Downloaded", "fee-schedule.xlsx", "attachment"),
        _tool("Downloaded", "fx-flow.png", "attachment"),
        _done("fetch-ticket", 0.04, 21000, "Fetch ticket finished: ticket and 2 attachments"),
    ],
    "write-spec": [
        _tool("Read", "work/BRK-1482/ticket.md"),
        _tool("Ran", "/openspec-propose fee-cap-before-fx"),
        _think("The fee schedule is in quote currency, so the cap has to apply before conversion."),
        _tool("Created", "specs/fee-cap-before-fx/spec.md", None, [96, 0]),
        _tool("Created", "specs/fee-cap-before-fx/proposal.md", None, [24, 0]),
        _done("write-spec", 0.11, 48000, "Write spec finished: spec.md with 3 scenarios"),
    ],
    "impact-scan": [
        _tool("Searched for", "applyFx(", "3 matches"),
        _tool("Read", "pricing/", "12 files"),
        _think("FxConverter, QuoteService, FeeTable and the quote screen in the frontend are affected."),
        _tool("Created", "work/BRK-1482/impact.md", None, [38, 0]),
        _done("impact-scan", 0.06, 27000, "Impact scan finished: 4 modules touched"),
    ],
    "implement": [
        _tool("Read", "pricing/QuoteService.java"),
        _tool("Read", "specs/fee-cap-before-fx/spec.md"),
        FolderAsk("implement", LinkedFolder(Path("../broker-frontend"), "../broker-frontend", "ask",
                                            "From CLAUDE.md, line 14", "The frontend lives in ../broker-frontend"),
                  False, "Read"),
        _tool("Read", "../broker-frontend/src/quote/FeeRow.tsx", "linked folder"),
        _tool("Searched for", "applyFx(", "3 matches"),
        _think("The cap applies in the quote currency, before conversion (spec section 2.3)."),
        _tool("Created", "pricing/FeeCapPolicy.java", None, [42, 0]),
        _tool("Edited", "pricing/QuoteService.java", None, [18, 4]),
        _tool("Edited", "fx/FxConverter.java", None, [6, 2]),
        _done("implement", 0.31, 112000, "Implement finished: 3 files changed"),
    ],
    "write-tests": [
        _tool("Read", "QuoteServiceTest.java"),
        _think("Cover the cap boundary at exactly 250.00 EUR, and just above it."),
        PermissionAsk("write-tests", "Bash", {"command": "mvn -q test"}, "Bash(mvn *)"),
        _tool("Created", "FeeCapPolicyTest.java", None, [88, 0]),
        _tool("Edited", "QuoteServiceTest.java", None, [31, 0]),
        _done("write-tests", 0.29, 94000, "Write tests finished: 2 test files"),
    ],
    "code-review": [
        _tool("Read the change", "6 files", None, [214, 37]),
        _think("FeeCapPolicy could be package-private."),
        _think("A test for a zero fee would make the boundary clear."),
        _tool("Finished the review", "", "no blocking issues"),
        _done("code-review", 0.08, 33000, "Code review finished: no blocking issues"),
    ],
    "open-mr": [
        _tool("Ran", "glab mr create --target-branch develop"),
        _done("open-mr", 0.02, 9000, "Opened the merge request to develop"),
    ],
}
