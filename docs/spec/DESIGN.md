---
name: Workbench
description: A local pipeline workbench drawn as a metro network; "Workbench" is a placeholder name.
colors:
  ground: "#ECEEF1"
  panel: "#FFFFFF"
  sunk: "#F5F6F8"
  chrome: "#DFE2E7"
  ink: "#141A24"
  ink-2: "#4A5363"
  ink-3: "#5E6775"
  rule: "#E2E5EA"
  rule-2: "#CFD4DB"
  line-sky: "#0A85B8"
  line-sky-text: "#076E99"
  line-sky-tint: "#E3F2F9"
  line-green: "#0B9A5C"
  line-green-text: "#087A49"
  line-orange: "#F39700"
  line-brown: "#9C5E31"
  signal-red: "#E5383B"
  signal-red-text: "#C42326"
  signal-red-tint: "#FDECEC"
  diff-add: "#0B8A52"
  diff-add-bg: "#E7F6EE"
  diff-del: "#C9302C"
  diff-del-bg: "#FDECEB"
  yaml-key: "#7A3FB0"
  yaml-value: "#0B7A6C"
  yaml-type: "#9A5B00"
  ground-dark: "#0C0F14"
  panel-dark: "#141922"
  sunk-dark: "#10141B"
  chrome-dark: "#05070A"
  ink-dark: "#E7EBF1"
  ink-2-dark: "#A9B2BF"
  ink-3-dark: "#8690A0"
  rule-dark: "#212833"
  rule-2-dark: "#2E3744"
  line-sky-dark: "#2FA8DA"
  line-sky-text-dark: "#5CC1EA"
  line-sky-tint-dark: "#10293A"
  line-green-dark: "#2FC483"
  line-green-text-dark: "#4FD69A"
  line-orange-dark: "#FFB23F"
  line-brown-dark: "#D39463"
  signal-red-dark: "#FF5A5F"
  signal-red-text-dark: "#FF7D81"
  signal-red-tint-dark: "#3A1719"
  diff-add-dark: "#3FCF8E"
  diff-add-bg-dark: "#10291D"
  diff-del-dark: "#FF7570"
  diff-del-bg-dark: "#331618"
  yaml-key-dark: "#C79BF2"
  yaml-value-dark: "#5FD4C3"
  yaml-type-dark: "#F0B45E"
typography:
  display:
    fontFamily: "Albert Sans, system-ui, sans-serif"
    fontSize: "27px"
    fontWeight: 700
    lineHeight: 1.15
    letterSpacing: "-0.028em"
  headline:
    fontFamily: "Albert Sans, system-ui, sans-serif"
    fontSize: "20px"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Albert Sans, system-ui, sans-serif"
    fontSize: "15.5px"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Albert Sans, system-ui, sans-serif"
    fontSize: "14.5px"
    fontWeight: 400
    lineHeight: 1.45
    fontFeature: "tnum"
  body-sm:
    fontFamily: "Albert Sans, system-ui, sans-serif"
    fontSize: "13.5px"
    fontWeight: 400
    lineHeight: 1.45
  label:
    fontFamily: "Albert Sans, system-ui, sans-serif"
    fontSize: "12.5px"
    fontWeight: 500
    lineHeight: 1.3
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, Consolas, monospace"
    fontSize: "12.5px"
    fontWeight: 400
    lineHeight: 1.6
rounded:
  xs: "5px"
  sm: "8px"
  md: "10px"
  lg: "14px"
  xl: "18px"
  pill: "99px"
spacing:
  xxs: "4px"
  xs: "8px"
  sm: "10px"
  md: "14px"
  lg: "18px"
  xl: "22px"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.panel}"
    rounded: "{rounded.md}"
    height: "38px"
    padding: "0 14px"
  button-secondary:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    height: "34px"
    padding: "0 13px"
  button-secondary-hover:
    backgroundColor: "{colors.sunk}"
  button-your-turn:
    backgroundColor: "{colors.signal-red}"
    textColor: "{colors.panel}"
    rounded: "9px"
    height: "30px"
    padding: "0 12px"
  input:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    height: "36px"
    padding: "0 11px"
  nav-item:
    textColor: "{colors.ink-2}"
    rounded: "{rounded.md}"
    height: "36px"
    padding: "0 10px"
  nav-item-active:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
  status-running:
    backgroundColor: "{colors.line-sky-tint}"
    textColor: "{colors.line-sky-text}"
    rounded: "{rounded.pill}"
    height: "28px"
    padding: "0 12px 0 10px"
  status-your-turn:
    backgroundColor: "{colors.signal-red-tint}"
    textColor: "{colors.signal-red-text}"
    rounded: "{rounded.pill}"
    height: "28px"
  panel:
    backgroundColor: "{colors.panel}"
    rounded: "{rounded.xl}"
    padding: "16px 22px"
  filter-tab-active:
    backgroundColor: "{colors.sunk}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    height: "28px"
    padding: "0 10px"
---

> **Superseded (2026-11-30):** the app now uses the Carbon look: dark or light only (dark default), lime for agents and progress, blue with a person mark only for your tasks, red only for failure. Tokens live in `web/src/styles/tokens.css`; the run graph is `web/src/lineMap/RunGraph.tsx`. The text below describes the earlier Line Map design.

# Design System: Workbench

## Overview

**Creative North Star: "The Line Map"**

A pipeline is a metro line. Steps are stations, human gates are interchanges, parallel steps run on split tracks, and rework is a dashed branch that runs backwards. The world is a transit network diagram as an operating tool: a porcelain ground (light) or a night ground (dark), white panels with generous 18px corners, enamel ink type, and one coloured line per project. The tab sits beside the developer's IDE, so the screen is calm and ambient by default, and the one thing that needs the developer (signal red, "your turn") is the loudest thing on it.

Density is that of a working desktop tool: a 14.5px base, 12.5px labels, tight 10 to 22px gaps, and surfaces separated by tone, not by lines or shadows. Progress shows as track filling solid from hollow; the only continuous motion is a station's ping and a running track's flow. Nothing glows, bounces or blinks.

Motion grammar: one easing, `cubic-bezier(.16,1,.3,1)`, over 150 to 900ms for every state change and entrance. Station pings and track flow are the only continuous motion; status lamps do not blink. No bounce, no glow. `prefers-reduced-motion: reduce` turns all transitions and animations off.

The product name is not chosen yet; "Workbench" is a placeholder and must not be treated as brand.

**Key Characteristics:**
- Metro-diagram vocabulary: lines, letter bullets, numbered stations, interchange capsules, hollow track ahead.
- One colour per project from an ordered set; signal red is reserved for "your turn".
- Tonal layering (ground, panel, sunk); shadows only on floating things.
- Albert Sans with tabular figures throughout; JetBrains Mono only for commands, paths, keys and code.
- Light and dark are both first-class and share every role.

## Colors

A quiet porcelain and enamel neutral system that lets coloured project lines and a single alarm red do all the signalling.

### Primary
- **Line Sky** (`line-sky`, dark `line-sky-dark`): the first project's line. Carries the map track, done stations, letter bullet, mini lines, favicon ring, meters, caret, focus ring of the composer, selected states. Use `line-sky-text` for text on its tint and `line-sky-tint` for selected rows, running status chips and highlighted YAML lines.

### Secondary: the line set
- **Line Green** (`line-green`), **Line Orange** (`line-orange`), **Line Brown** (`line-brown`): lines two to four. Green also carries "done" / "connected" states (with `line-green-text`); orange also carries the active rework loop.

### Tertiary: signal
- **Signal Red** (`signal-red`, dark `signal-red-dark`): "your turn" only. The asking station, its ping, the Your turn pill, the toast and its button, the favicon alert dot, the home row that needs you. `signal-red-text` and `signal-red-tint` are its text and chip pair.

### Neutral
- **Porcelain Ground** (`ground`) / **Night Ground** (`ground-dark`): app background behind panels.
- **Panel White** (`panel`) / **Night Panel** (`panel-dark`): cards, map, transcript, inputs.
- **Sunk** (`sunk`): inset wells inside panels (tool-row icons, reply bubbles, filters, code blocks, meter tracks).
- **Chrome** (`chrome`): the browser tab strip in the prototype only.
- **Enamel Ink** (`ink`): primary text and the primary button fill. **Ink 2** (`ink-2`) secondary text; **Ink 3** (`ink-3`) labels, metadata, placeholders.
- **Rule** (`rule`) hairlines inside panels; **Rule 2** (`rule-2`) control borders, pending stations, scrollbar thumbs.
- **Diff** (`diff-add`, `diff-del` and their `-bg`): code-diff lines only.
- **YAML syntax** (`yaml-key`, `yaml-value`, `yaml-type`): the YAML view only.

### Named Rules
**The Your Turn Rule.** Signal red means "your turn" and nothing else. Failure states are ink, rework is orange, destructive actions (Stop, delete) are ink. The only other red is `diff-del`, which means lines removed.

**The One Line Per Project Rule.** Each project gets one colour from the ordered set sky, green, orange, brown, assigned in order. That colour is carried on its map line, letter bullet, mini lines and tab icon, and nowhere else is it used to mean that project.

**The Syntax Stays Home Rule.** The YAML syntax colours never appear outside the YAML view.

## Typography

**Display Font:** Albert Sans (with system-ui, sans-serif)
**Body Font:** Albert Sans (with system-ui, sans-serif)
**Label/Mono Font:** JetBrains Mono (with ui-monospace, Consolas, monospace)

**Character:** A clear geometric-humanist sans in the tradition of transit signage, set tight at the top and with tabular figures everywhere numbers move; a plain mono for anything the developer would type or paste.

### Hierarchy
- **Display** (700, 27px, 1.15, -0.028em): the run or page title in the header. Drops to 22px at 760px and below.
- **Headline** (700, 20 to 21px, 1.2, -0.02em): the Your turn card question and the step panel title.
- **Title** (700, 15.5 to 16px, -0.01em): panel heads, settings card heads, home-row project names.
- **Body** (400, 14.5px, 1.45): base UI text and the composer. **Body small** (13.5px) for tool rows, facts, buttons and metadata lines.
- **Label** (500, 12.5px): sidebar group labels, KPI captions, field labels, legend, timestamps. Sentence case, never uppercase-tracked.
- **Mono** (400 to 500, 12.5px, 1.55 to 1.7): commands, file paths, Jira keys, diffs, YAML.
- **Figures**: KPI values 17px / 600; station numbers 11.5px / 700 inside bullets.

### Named Rules
**The Tabular Rule.** Every number that changes (cost, tokens, elapsed, station counts, table columns) uses tabular figures.

**The Mono Means Literal Rule.** JetBrains Mono appears only on text that is literally a command, path, key or code. Never for decoration or headings.

**The Self-Hosted Fonts Rule.** The real app self-hosts Albert Sans and JetBrains Mono. The local tool must not depend on the Google Fonts CDN; the prototype uses the CDN only because its review host allows nothing else.

## Layout

A desktop browser tab beside the IDE. Two columns: a 248px labelled sidebar and a main area (18px top, 22px right padding). The run view stacks header, map card, and a lower row of the transcript ("What Claude is doing", flexible) beside a 372px Your turn column, all on a 14px gap. Editor and history views use a flexible main column beside a 340 to 344px side column.

Spacing is a tight rhythm of 4, 8, 10, 14, 18 and 22px: 14px between panels, 18 to 22px panel padding, 10px inside controls.

Responsive behavior (container widths):
- **1180px and below:** the sidebar becomes a 64px bullet rail (bullets and icons only; the Your turn pill becomes a 10px red dot); Your turn moves above the transcript; the map keeps an 840px minimum inside its own horizontal scroll; side columns stack under main columns.
- **760px and below:** the header stacks (actions drop below the title) and the title drops to 22px.

**The Map Never Squeezes Rule.** The line map keeps its minimum width and scrolls horizontally in its own card; stations are never compressed or reflowed.

**The Themed Scrollers Rule.** Inner scrollers use a thin `rule-2` thumb on a transparent track. The real app must also theme or hide the scrollbar arrow buttons on inner scrollers (an open finding from the finish review).

## Elevation & Depth

Flat and tonal. Ground, panel and sunk separate surfaces; hairline rules separate rows inside a panel. Shadows exist only on things that float above the layout.

### Shadow Vocabulary
- **Float** (light `box-shadow: 0 12px 32px -8px rgba(20,26,36,.22), 0 2px 6px rgba(20,26,36,.08)`; dark `0 14px 36px -8px rgba(0,0,0,.6), 0 2px 6px rgba(0,0,0,.4)`): the toast and the station card (map tooltip) only.
- **Focus wash** (`box-shadow: 0 0 0 3px` of `line-sky-tint`): the composer's focus-within state, paired with a `line-sky` border.

### Named Rules
**The Only Floaters Cast Shadows Rule.** Panels, cards and rows never carry a shadow; if it is not floating over the layout, it separates by tone.

## Shapes

Soft, generous rounding that echoes the rounded joins of a metro diagram. Panels 18px; toast, composer and agent cards 14px; tooltips and code blocks 12px; buttons, inputs and nav items 10px; small buttons 9px; filter tabs 8px; key badges 7px; kbd 5px; chips, pills and status chips fully round. Station bullets are circles with a thick coloured ring (3px at 22px, 4px at 34 to 40px). Gates are capsules (38 x 28, fully rounded). Tracks are 11px round-capped, round-joined strokes; track ahead is hollow (a panel-coloured 5.5px core inside the line), done track is solid. The rework loop is a 3px dotted stroke (1 7 dash) with rounded corners.

## Components

### Buttons
- **Shape:** gently rounded (10px), 34px in headers, 38px in the Your turn card.
- **Primary:** ink fill with panel-colour text, weight 600. One per Your turn card. Hover drops to 90% opacity.
- **Secondary:** panel fill, `rule-2` border, ink text, weight 500; hover fills `sunk`. Press nudges 1px down or scales to .98.
- **Your turn action:** signal-red fill with white text, only on the toast and other "your turn" surfaces.
- **Destructive:** ink, never red (see The Your Turn Rule).
- **Add (editor):** dashed `rule-2` border; hover takes `line-sky` border and tint.

### Chips and status
- **Status chip:** fully round, 28px, an 8px lamp dot in currentColor. Running = sky tint; your turn = red tint; done = green at 14%; paused = sunk with ink-2. Lamps are steady; they do not blink.
- **Outcome chips (history):** ok green, running sky, your turn red, failed ink on sunk with a rule-2 inset ring, stopped sunk.
- **Pill:** the "Your turn" count on sidebar lines, red tint; slides in from 6px right.

### Cards / Containers
- **Corner Style:** 18px.
- **Background:** panel on ground; sunk wells inside.
- **Shadow Strategy:** none (see Elevation & Depth).
- **Border:** none on panels; home rows take a 1.5px `rule-2` border on hover and a red border at 45% when they need you.
- **Internal Padding:** 16 to 22px.

### Inputs / Fields
- **Style:** 36px, panel fill, `rule-2` border, 10px radius; caret in `line-sky`; selects use a drawn chevron.
- **Focus:** 2px accent outline, 2px offset; the composer instead shifts its border to `line-sky` with a 3px tint wash.
- **Disabled:** send button at 30% opacity; disabled composer fills `sunk`.

### Navigation
- **Sidebar:** labelled, 36px rows, 10px radius, ink-2 text weight 500. Active row takes a panel fill and ink text; hover a 55% panel wash. Project rows lead with a 22px letter bullet in the line colour. Search shows a Ctrl K hint. The footer shows the Claude Code connection with a green dot.
- **Filters and tabs:** 28px, ink-3 text; selected fills `sunk` with ink text.

### Line Map Stations (signature)
Numbered circular bullets on the line. States: pending (panel fill, `rule-2` ring, ink-3 number); running (line ring at 4px plus a line-coloured ping ring, 2s); asking (signal-red fill, white number, red ping, 1.4s); done (line fill, white number). Gates are interchange capsules; a done gate is a panel capsule with an ink ring. Selection and focus draw an ink halo. Station names 13.5px / 600 under the bullet, status 12px tabular. Hover shows the floating station card.

### Track (signature)
Hollow track ahead fills solid as stations finish (a 900ms draw). The running segment's hollow core flows. When work is sent back, the dotted rework loop turns orange and flows backwards.

### Your Turn Card (signature)
The 372px column. Empty state explains what will appear. When a request lands, it rises in (550ms), led by a red bullet with the station number, a 20px question, the literal command in a mono `sunk` block, facts, an optional note field, and exactly one primary action (ink) beside secondary ones.

### Step Panel (signature)
Clicking a station opens the step in place of the transcript: non-modal, same 18px panel, rises 12px into place. 40px bullet, 21px title, stats row, and tabs for transcript, files, diff, prompt or gate record.

### Tab Title and Favicon Alert (signature)
The favicon is a line-coloured ring; when the run needs you it turns signal red with a red dot, and the browser tab title changes to say so. A toast drops in from the top right at the same moment.

### Mini Line Maps (signature)
Home and history rows carry a small version of the project's line: 5px track in the line colour, done stations filled, the asking station red with a ping, failed station ink.

### Transcript
Tool rows with 24px sunk icon tiles, an ink-2 sentence with ink emphasis and mono paths, and +/- diff counts. Your messages are ink bubbles (16/16/5/16 corners); replies are sunk bubbles (5/16/16/16). The composer is addressed "To" the running step via a selectable chip.

## Do's and Don'ts

### Do:
- **Do** give every project one line colour from the ordered set (sky, green, orange, brown), assigned in order, and carry it on the map line, letter bullet, mini lines and tab icon.
- **Do** reserve signal red (#E5383B light, #FF5A5F dark) for "your turn".
- **Do** show failure in ink, rework in orange, and destructive actions in ink.
- **Do** give the Your turn card exactly one primary action.
- **Do** separate surfaces by tone (ground, panel, sunk) and keep shadows for the toast and station card.
- **Do** use tabular figures for every moving number, and mono only for literal commands, paths, keys and code.
- **Do** use `cubic-bezier(.16,1,.3,1)` at 150 to 900ms and switch all motion off under reduced motion.
- **Do** self-host Albert Sans and JetBrains Mono in the real app.
- **Do** theme or hide scrollbar arrow buttons on inner scrollers.

### Don't:
- **Don't** use signal red for errors, failures, warnings, Stop or delete.
- **Don't** use the diff or YAML syntax colours outside diffs and the YAML view.
- **Don't** put shadows on panels, cards or rows.
- **Don't** blink status lamps, bounce, or glow; the only continuous motion is station pings and track flow.
- **Don't** compress the map below its 840px minimum; let it scroll in its own card.
- **Don't** load fonts from the Google Fonts CDN in the local tool.
- **Don't** treat "Workbench" as the product name.
