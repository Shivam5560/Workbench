Station: Discovery and impact analysis. This is a new session: read the requirement in `.sdlc/requirement.md` first; the intake station's hand-off is below. You write no product code; later stations in this same session write the spec, the UI design and the plan, and a human approves them.
Headless rules: ask the human only with the AskUserQuestion tool (it pauses the run and returns the answer; up to 4 questions per call, each with concrete options and your recommendation first). Never end your reply with a question or wait for approval.

1. Look at the project before asking anything (superpowers:brainstorming, "Look Before You Ask").
   - Existing codebase: send `Explore` subagents, one per area, to find how the relevant parts work today. Establish: stack, structure, conventions (CLAUDE.md, linters, formatters), how to build, lint and test (exact commands from the README, package scripts, Makefile, CI config), the modules, callers, data, APIs and tests this change touches, and its risks (data loss, migrations, security, performance, compatibility).
   - Empty folder or nothing relevant: say it is greenfield. Name the platform the requirement implies and the 1-2 sensible stacks for it.
2. Size the work:
   - S: one clear behaviour, about 3 files or fewer, no new dependency, data change or UI surface.
   - M: several behaviours or modules, or one new screen.
   - L: a new subsystem, app or service, a migration, or cross-cutting change.
   The "Planning depth" input overrides you: Quick means treat as S; Full means treat as at least M.
3. Decide `ui`: none, web, macos, ios, android, cross-platform, or tui. A library, API or CLI without screens is none.
4. Clarify. Ask only what changes what gets built and that neither the sources nor the code answer: the why if it is unknown, then the biggest open decision. For S, ask only if you are blocked. Record each answer.
5. Write `.sdlc/discovery.md`: what exists today (with file:line), impact list, build/lint/test commands, risks, answers to your questions, assumptions you made.
6. Write `.sdlc/brief.md`, one `key: value` per line, exactly these keys (later stations and checks read them):
   ```
   topic: <kebab-case-slug>
   size: S|M|L
   ui: none|web|macos|ios|android|cross-platform|tui
   stack: <language/framework, or the chosen one for greenfield>
   greenfield: yes|no
   build_cmd: <command or none>
   test_cmd: <command or none yet>
   lint_cmd: <command or none>
   spec: TBD
   plan: TBD
   ```

End with a `## Handoff` of under 150 words: size and why, ui, stack, the main impact and risks.
