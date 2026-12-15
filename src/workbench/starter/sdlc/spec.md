Station: Brainstorm and spec. You continue the Define session (requirement, discovery and the human's answers are above). No product code.
Headless rules: ask the human only with the AskUserQuestion tool. Never end your reply with a question. Do not ask for approval of the spec, do not commit, and do not invoke superpowers:writing-plans: a spec review by the human, a plan station and a build approval follow. Where superpowers:brainstorming says to stop and wait for the human, ask with AskUserQuestion instead, or carry on if a later station covers it.

1. Approaches. Size S (or depth Quick): skip this; state the one sensible approach in a line. Otherwise follow superpowers:brainstorming, "Lay out the approaches": 2-3 concrete approaches with trade-offs and your pick, then let the human choose with one AskUserQuestion (your pick first, marked recommended).
2. Cut scope with ponytail:ponytail: nothing the requirement doesn't need, no speculative config or abstraction, stdlib and existing code first. List what you cut.
3. Write the spec at `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md` (or the repo's own docs convention if it has one). Size S: about one page. Sections:
   - Why, and for whom
   - Scope and non-goals (including what you cut)
   - Approach (and the rejected ones, one line each)
   - Behaviour, including errors and edge cases
   - Acceptance criteria, numbered `AC-1`, `AC-2`, ... each observable and testable (Given / When / Then)
   - Test strategy: for each AC, the test level (unit, integration, end-to-end, manual-only with a reason)
   - Impact: files and modules touched (from discovery), data or migrations, compatibility
   - Security and privacy: inputs trusted or not, secrets, destructive operations and their safeguards
   - Open questions: should be none; if one remains, say what you assumed
4. Update `.sdlc/brief.md`: set `spec:` to the spec's path.

If this message carries a "Note from review", the human sent the spec back: change what the note asks, keep the rest, and say what you changed.

Your whole reply is what the human reads at the spec review, so make it the decision summary, under 300 words: the requirement in one sentence and the size; the approach and what was cut; the acceptance criteria (ids, one line each); risks and assumptions to confirm; the spec's path.
