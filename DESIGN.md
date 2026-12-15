---
name: Workbench
description: Runs agent pipelines on your project and shows each run as a train on a signal-box panel, in a station hall at night.
colors:
  ground: "#0B0A09"
  chrome: "#0E0D0B"
  panel: "#141210"
  sunk: "#0F0D0B"
  ink: "#F4EFE6"
  ink-2: "#C3BCB0"
  ink-3: "#958D81"
  rule: "#25211C"
  rule-2: "#3A342C"
  accent: "#E2B260"
  accent-text: "#F0CC8A"
  on-accent: "#1A1408"
  human: "#8FB2FF"
  human-text: "#C3D5FF"
  on-human: "#0B1226"
  danger: "#F06A5F"
  danger-text: "#FFA79F"
  done: "#B9A3FF"
  paint: "#F4EFE6"
  track: "#3A342C"
  enamel: "#110F0D"
  enamel-2: "#171410"
  plate: "#0E0C0A"
  flap-black: "#1E1A15"
  light-ground: "#F7F3EC"
  light-panel: "#FFFDF9"
  light-ink: "#1B1712"
  light-accent: "#B8862E"
  light-accent-text: "#7E5913"
  light-human: "#3B63D6"
  light-danger: "#C8392F"
  light-done: "#6A4FD0"
  light-paint: "#1B1712"
  light-track: "#D9CFBF"
  light-enamel: "#FBF8F2"
typography:
  display:
    fontFamily: "Instrument Serif, Iowan Old Style, Georgia, serif"
    fontSize: "28px"
    fontWeight: 400
    lineHeight: 1.05
  title:
    fontFamily: "Inter Tight, -apple-system, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 700
    letterSpacing: "0.12em"
  label:
    fontFamily: "Inter Tight, -apple-system, system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 600
    letterSpacing: "0.14em"
  body:
    fontFamily: "Inter Tight, -apple-system, BlinkMacSystemFont, Segoe UI, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
    fontFeature: "\"tnum\""
  numeral:
    fontFamily: "JetBrains Mono, ui-monospace, Consolas, monospace"
    fontSize: "17px"
    fontWeight: 600
rounded:
  xs: "3px"
  sm: "6px"
  md: "8px"
  lg: "12px"
  xl: "14px"
  pill: "999px"
components:
  button:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    height: "34px"
    padding: "0 13px"
  button-hover:
    backgroundColor: "{colors.sunk}"
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
    rounded: "{rounded.sm}"
    height: "34px"
    padding: "0 13px"
  button-your-turn:
    backgroundColor: "{colors.human}"
    textColor: "{colors.on-human}"
    rounded: "{rounded.sm}"
  panel:
    backgroundColor: "{colors.panel}"
    rounded: "{rounded.lg}"
  status-chip:
    backgroundColor: "{colors.sunk}"
    textColor: "{colors.ink-2}"
    rounded: "{rounded.xs}"
    height: "36px"
  flap-cell:
    backgroundColor: "{colors.flap-black}"
    textColor: "{colors.ink}"
    rounded: "2px"
    width: "0.74em"
    height: "1.34em"
  name-plate:
    backgroundColor: "{colors.plate}"
    textColor: "{colors.ink-2}"
    typography: "{typography.label}"
---

# Design System: Workbench

## Overview

**Creative North Star: "The Signal Box"**

Workbench is a signal box. A run is a train on its route: the departure board says what runs, the mimic panel shows where it is, the train graph shows where the time went. Dark is a station hall at night: warm obsidian black, one champagne gold, ivory paint. Light is warm parchment with ink. The Departure Board stays: flap cells, a mimic panel, a train graph. There are exactly two themes, chosen in the app.

The system is dense and instrument-like: serif titles, small Inter Tight caps labels, mono numerals, 3 to 14px corners, hairline bevels, and colour that means state and nothing else. It refuses the dark dev-tool dashboard of cards with one neon accent.

**Key Characteristics:**
- Four state meanings, each with one colour, in both themes. No green anywhere.
- Split-flap cells for status words, matte black in both themes.
- The run view is a mimic panel: stage sections, name plates, track, trains, signals, sidings.
- Motion marks a live change only. Nothing animates on load.
- Copy is plain, in ASD-STE100 style.

## Colors

A warm obsidian ground carrying one gold, one blue and one red that mean state, plus ink for done. Never decoration.

### Primary
- **Champagne Gold** (accent, #E2B260): an agent is working. Also the focus ring, the caret, meters and the live train. Primary buttons use the `--accent-fill` gradient (gold in dark, ink in light) with `--on-primary` text.

### Secondary
- **Calling-On Blue** (human): waiting for you. Your-turn signal aspect, the person mark, the your-turn plate, train and button, the "needs you" pill and row tint.

### Tertiary
- **Danger Red** (danger): a step failed. Failed plate, track, lamp, timeline dot.
- **Violet Lamp** (done, #B9A3FF dark / #6A4FD0 light) with **Ivory Paint** (paint): done. A cleared block's track, the plate edge, the lamp and stage progress all turn violet (track #9F86F0 dark / #7C62DB light). There is no green.

### Neutral
- **Board Ground / Chrome / Panel / Sunk**: page, sidebar housing, panels, recessed wells (chips, segmented controls, status chip).
- **Enamel / Enamel-2 / Plate**: the mimic panel face, its stage sections, and the name plates.
- **Ink / Ink-2 / Ink-3**: primary, secondary, tertiary text. **Rule / Rule-2**: hairlines and stronger edges. **Track**: unlit track ahead.
- Diffs use blue for additions and red for deletions.
- Light theme swaps every neutral and darkens each signal colour for contrast (see `light-*` tokens); meanings do not change.

### Named Rules
**The One Meaning Rule.** Gold = agent working, blue = waiting for you, red = failed, violet = done (lamp, plate edge, cleared track). No green. No colour appears for decoration. Text on a tint uses the `-text` variant, never the raw signal colour. One exception: the pipeline editor map has no run state, so there hue tells stages apart (`--stage-1`..`6`), each also named underneath.

**The Project Bullet Rule.** A project's own colour (proj-1..4) marks only its bullet. Tracks and progress always use the state colours.

## Typography

**Display Font:** Instrument Serif (400), fallback Iowan Old Style, Georgia
**Body and Label Font:** Inter Tight (400 to 700), fallback system sans
**Mono Font:** JetBrains Mono (400 to 600)

**Character:** A serif for names you read, small Inter Tight caps for labels you scan, mono for every number and every flap letter.

### Hierarchy
- **Display** (serif 400, 28px, 1.05): run and page titles. Brand name 22px, line-row project names 22px, toast titles 18px.
- **Title** (Inter Tight 700, 14px, 0.12em, caps): panel headings ("Your turn", "Files changed").
- **Label** (Inter Tight 600 to 700, 10.5 to 12px, 0.08 to 0.18em, caps): buttons (13.5px, 0.07em), KPI captions, table heads, stage-section names, siding labels.
- **Body** (400, 14px, 1.45, tabular figures): sentences, descriptions.
- **Numeral** (mono 600, 17px for KPIs, 22px for timeline figures, 11px on plates and ticks): cost, tokens, durations, counts. Flap letters are mono 600 too.

### Named Rules
**The Serif Titles Rule.** h1 to h3 and names of things (brand, project) are Instrument Serif. Small panel headings, buttons, plate names and labels are Inter Tight caps. Sentences stay sentence case.

**The Mono Numbers Rule.** Every number, time, cost and path is JetBrains Mono with tabular figures, so columns of figures do not jitter on live updates.

## Layout

A fixed sidebar (chrome housing) and a content column. The run view's first viewport: flap status chip and run numbers on top, the mimic panel full width, then Your turn or the step panel beneath in a row of panels. Home is a departures board: one flush list of line rows (14px 18px padding, hairline between rows), not separate cards.

**The Map Never Squeezes Rule.** Below a 1180px container the mimic panel keeps an 840px minimum and scrolls inside its card. The timeline keeps a 640px minimum.

## Elevation & Depth

Flat, built from tone and hairlines. The dark ground carries a faint warm gold glow at the top right. Panels carry a one-pixel top bevel (`--bevel`, an inset light line). The mimic panel and timeline are recessed: an inset hairline plus an inner shadow. Lit things glow: lamps and trains get a small coloured drop-shadow in their own signal colour. Only floating layers (hover cards, toasts) use the float shadow.

**The Bevel Not Shadow Rule.** Surfaces at rest get a bevel, not a drop shadow. Selected segmented buttons rise with bevel plus a 1px shadow; buttons sink 1px while held.

## Shapes

Radii: 3px (xs) for chips, pills, keys and the status chip; 6px (sm) for buttons, nav items and inputs; 8px (md) for wells; 12px (lg) for panels, the line board, the mimic panel and toasts; 14px (xl) for the largest surfaces; 999px for round pills. Flap cells keep 2px. Track ends are butt, track joins round. Icons are stroked line drawings in a 12px box, never filled.

## Components

### Buttons
- **Shape:** 6px corners, 34px high, Inter Tight caps 13.5px with 0.07em tracking, bevel.
- **Default:** panel fill, rule-2 edge; hover sinks to sunk fill; active translates 1px down.
- **Primary:** `--accent-fill` gradient (gold in dark, ink in light), `--on-primary` text. At your turn the act button is blue with on-human text.
- **Disabled:** 45% opacity, no movement.

### Segmented control
Sunk well with 2px padding; options in Inter Tight caps 12px; the pressed option is a raised panel with bevel. Used for Map/Timeline, Topology/Time, Plain/Duration/Cost.

### Status chip (signature)
A sunk 36px chip with 3px corners: a lamp, a flap word ("YOUR TURN", "RUNNING"), "at", the flap station name, then the plain sentence. Edge and lamp take the state colour; the your-turn lamp blinks.

### Split-flap cell (signature)
One cell per character, 0.74em by 1.34em, 2px corners, top half lighter than the bottom with a black split line, inset highlight and a 1px black outline. Cells are warm black in **both** themes, as on a real board. Letters are JetBrains Mono 600. Letter tones: gold, blue, red, ivory (done), dim. Screen readers read the plain text; cells are decoration.

### Mimic panel (signature: the run map)
- **Stage sections:** enamel-2 panels with an engraved caps label at the bottom left and a done count in mono at the right, over a thin progress rule that fills violet. The section edge takes gold while an agent works in it, blue while it waits for you.
- **Name plates:** plate fill, rule-2 edge, caps name, a lamp at the left, a mono sub-line (time, "Your turn", type). Running: gold edge and lamp. Your turn: blue edge, blue-tinted fill, blinking lamp. Failed: red edge, red tint, red text. Done: ink lamp.
- **Track:** dark ahead; paint (ivory or ink) once done; gold marching dashes on the block an agent works; blue marching dashes at your signal; red when failed.
- **Signals and person mark:** a step that needs you (gate, input) stands behind a signal post with a head and an aspect lamp, and a person mark above the plate. The aspect blinks blue at your turn and goes ink when done.
- **Trains:** one small gold block (blue at your turn) with a mono label per live block, glowing in its colour; trains glide to the next block when the run moves on.
- **Sidings:** a send-back loop is a dotted siding labelled "SEND BACK"; while it is worked it turns gold and its dashes run backwards.
- **Legend:** short coloured bars (Done, Agent working, Your task, Failed, Ahead) beside the toolbar.

### Timeline (signature: the train graph)
A Marey chart: stations down the left (caps names; yours in blue text), time along the bottom with mono ticks. Each stretch of work is a 7px round-capped bar on its row: paint done, gold running, blue waiting for you, ink-3 stopped, red dot where it failed. Vertical links show where the run went next; a send-back climbs as a gold dashed link; idle gaps are dotted. A gold "now" line marks the present. Above it, four mono figures in sunk wells: run time, agents working, waiting for you, sent back (red when non-zero).

### Line rows (home)
Rows on one board: project bullet, serif project name with mono path, a flap status word plus a plain line, a route strip (mini track with state-coloured stops). A row that needs you takes the blue tint.

### Logo (Flap W)
One split-flap cell turned to a W: warm black cell, lighter top half, black split line with two side pins, ivory W stroke. The favicon and brand mark are this cell. It stays warm black in both themes.

### Motion
- **The Live Change Only Rule.** Things move only when the run changes while you watch: a flap cell turns (0.28s, staggered 22ms per cell) only when its character changes after first render; a plate is stamped and pings a ring when it finishes; a failed plate shakes once with a red ring; the next track draws in; trains glide (0.7s). Nothing animates on load. Ongoing motion is limited to the marching dashes on live track and the blinking your-turn lamp.
- **The Reduced Motion Rule.** Under `prefers-reduced-motion: reduce` all transitions and animations stop, including flap turns and the blinking lamp. State stays readable from colour and text alone.
- Theme change is a lamp change: a 0.3s colour crossfade, never a flash.

## Do's and Don'ts

### Do:
- **Do** keep each state colour to its one meaning in both themes (The One Meaning Rule).
- **Do** set titles and names in Instrument Serif, labels and buttons in Inter Tight caps, and every number and flap letter in JetBrains Mono.
- **Do** show additions in diffs in blue and deletions in red.
- **Do** keep flap cells warm black in light theme too.
- **Do** show your steps with a signal and the person mark, and send-backs as a siding.
- **Do** animate only on live change, and honour reduced motion.
- **Do** write copy in ASD-STE100 style: short active sentences, one idea per sentence, one term per thing (pipeline, step, station, stage, gate, check, run, "Your turn").

### Don't:
- **Don't** use gold, blue or red for decoration, branding or emphasis.
- **Don't** use green anywhere, including diffs and done states.
- **Don't** use a project's colour on track or progress.
- **Don't** turn a flap cell on first render or on a re-render that does not change its character.
- **Don't** use corners above 14px or drop shadows on resting surfaces.
- **Don't** squeeze the mimic panel below 840px; scroll it inside its card.
