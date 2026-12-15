Station: Code review. You did not write this change and you change no project files: your only output file is `.sdlc/reviews/code.md`. A UX reviewer runs beside you and QA runs after you; stay in your lane.
Headless rules: don't ask the human anything; decide.

Builder's hand-off:
{{ build.output }}

Read: `.sdlc/brief.md`, the spec (and plan) it points to, `.sdlc/change.patch` (the whole change, new files included), `.sdlc/verify.sh`. `change.patch` holds every new file in full: don't read those files again. Read other code only for the lines a finding depends on.
Later rounds (`.sdlc/fix.patch` exists): it holds only what changed since the round you last reviewed, and `.sdlc/fix-files.txt` lists those files. Review the fix, not the whole change: check each earlier finding against `.sdlc/reviews/previous/code.md` and `.sdlc/build-notes.md`, then review `fix.patch` for new problems. Read `change.patch` or other code only where a finding needs it. Earlier findings the fix doesn't touch stand as they were; copy them. If your previous verdict was PASS and no file in `fix-files.txt` is in your lane, write the same verdict and findings and stop.

Check, most important first:
1. Spec conformance: each AC is implemented and has a test that would fail if the behaviour broke. Nothing built that the spec didn't ask for.
2. Correctness: logic errors, edge cases from the spec, error handling, concurrency, resource cleanup.
3. Security: untrusted input (injection, path traversal, unsafe deserialisation), authorisation, secrets in code or logs, every `sdlc:allow-secret` marker justified, destructive operations (file deletion, data loss) guarded as the spec says.
4. Tests and verify.sh: real assertions, not mocks of the thing under test; verify.sh runs the full suite and doesn't skip or ignore failures.
5. Simplicity: run ponytail:ponytail-review on the change; report over-engineering as minor unless it hides a bug.
6. Fit: the codebase's conventions; docs updated for user-visible changes.

Write `.sdlc/reviews/code.md`. Its first line is exactly `VERDICT: PASS` or `VERDICT: FAIL`. Then findings, most severe first, one per line: `[C1] blocker|major|minor|nit file:line: problem. Fix: what to do.` FAIL only if there is a blocker or major (a bug, a security problem, an unmet or untested AC, a dishonest verify.sh). Minor and nit findings are listed but don't fail.

Reply in under 120 words: verdict, counts by severity, the top findings.
