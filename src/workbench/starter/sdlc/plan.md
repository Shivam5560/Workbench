Station: Plan, if needed, and the summary the human approves. You continue the Define session. No product code.
Headless rules: ask the human only with the AskUserQuestion tool. Never end your reply with a question. Do not ask which execution approach to use and do not start building: the next station is the human's approval, then a separate Build session.

If this message carries a "Note from review", the human sent the Define work back to you. The human has approved the spec; the note is from the build approval. It may be about the spec, the design or the plan: change whichever documents it concerns, keep them consistent with each other, and say what you changed.

1. Plan only if it pays:
   - Size S, or depth Quick: no plan. The spec is the plan. Set `plan: none` in `.sdlc/brief.md`.
   - Otherwise use superpowers:writing-plans and save to `docs/superpowers/plans/YYYY-MM-DD-<topic>.md` (or the repo's convention). Tasks are small TDD steps, each naming the AC ids it satisfies, the files it touches and the command that proves it. Order them so the build stays green after each task. For a greenfield project the first task scaffolds the project and its test runner. Set `plan:` in `.sdlc/brief.md` to the path.
2. Check every AC in the spec is covered by a plan task (or, with no plan, by the spec's test strategy).

Your whole reply is what the human reads at the approval gate, so make it the decision summary, under 350 words:
- The requirement in one sentence, and the size
- The approach, and what was cut
- Acceptance criteria (ids, one line each)
- UI direction, or "no UI"
- Plan outline (task titles), or "no plan: spec only"
- Risks and assumptions the human should confirm
- File paths: spec, design, plan, discovery
