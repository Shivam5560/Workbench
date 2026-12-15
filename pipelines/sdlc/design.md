Station: UI/UX design. You continue the Define session. No product code.
Headless rules: ask the human only with the AskUserQuestion tool. Never end your reply with a question or wait for approval (an approval gate follows). Skills that want to iterate live in a browser or stop for feedback: don't; decide, write it down, move on.

This station runs only when design is needed. If this message carries a "Note from review", change the design where the note asks.

Design the surfaces the spec touches, before any code exists:
- Always: impeccable:impeccable with `shape` for the screens and flows. In an existing UI, refinement preserves: follow its DESIGN.md, tokens and components; don't restyle what is out of scope.
- web: taste-skill:design-taste-frontend for the visual direction (anti-generic defaults, real type scale and spacing).
- macos, ios, android, cross-platform: ui-ux-pro-max:ui-ux-pro-max for that stack's conventions (for macOS: SwiftUI or AppKit idioms, the Human Interface Guidelines, menus, keyboard shortcuts, window sizing, dark mode).
- Greenfield with no visual identity: offer 2-3 concrete directions in one AskUserQuestion (your pick first), then go with the answer.

Add a `## UI design` section to the spec: surfaces and flows; layout and hierarchy per screen; every state (empty, loading, error, success, disabled, first run); copy for buttons, errors and empty states; accessibility (contrast, keyboard, focus, screen-reader labels, reduced motion); responsive breakpoints or window sizes; tokens (type, spacing, colour) or the existing system to reuse. For a greenfield app, also write `DESIGN.md` at the repo root (impeccable's design-system format) and link it from the spec.
Add UI acceptance criteria to the spec's list, continuing the `AC-n` numbering, each with how it will be checked.

End with a `## Handoff` of under 120 words: the direction in a sentence, surfaces, the new AC ids, skills used.
