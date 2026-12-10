---
name: Workbench
description: Runs agent pipelines on your project and shows each run as a train on a signal-box panel.
colors:
  ground: "#131517"
  chrome: "#0B0C0D"
  panel: "#1A1D20"
  sunk: "#0E0F10"
  ink: "#F2F1EC"
  ink-2: "#B9BFC4"
  ink-3: "#8A9197"
  rule: "#272B2F"
  rule-2: "#383E43"
  accent: "#FFB21A"
  accent-text: "#FFC95C"
  on-accent: "#121212"
  human: "#5AA9FF"
  human-text: "#A8D0FF"
  on-human: "#05172B"
  danger: "#FF4A3D"
  danger-text: "#FF9C94"
  done: "#5FD27A"
  paint: "#F2F1EC"
  track: "#39434A"
  enamel: "#161C20"
  enamel-2: "#1C2429"
  plate: "#0E1316"
  flap-black: "#222528"
  light-ground: "#E7E8E4"
  light-panel: "#FFFFFF"
  light-ink: "#111315"
  light-accent: "#F2A200"
  light-accent-text: "#8A5300"
  light-human: "#1F6FD1"
  light-danger: "#C8231A"
  light-done: "#1E8A43"
  light-paint: "#111315"
  light-track: "#C9CCC7"
  light-enamel: "#F7F7F4"
typography:
  display:
    fontFamily: "Saira Condensed, Saira Semi Condensed, system-ui, sans-serif"
    fontSize: "28px"
    fontWeight: 700
    lineHeight: 1.05
    letterSpacing: "0.02em"
  title:
    fontFamily: "Saira Condensed, Saira Semi Condensed, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 700
    letterSpacing: "0.12em"
  label:
    fontFamily: "Saira Condensed, Saira Semi Condensed, system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 600
    letterSpacing: "0.14em"
  body:
    fontFamily: "Saira Semi Condensed, -apple-system, BlinkMacSystemFont, Segoe UI, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
    fontFeature: "\"tnum\""
  numeral:
    fontFamily: "JetBrains Mono, ui-monospace, Consolas, monospace"
    fontSize: "17px"
    fontWeight: 600
rounded:
  xs: "2px"
  sm: "3px"
  md: "4px"
  lg: "6px"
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
    rounded: "{rounded.sm}"
    height: "36px"
  flap-cell:
    backgroundColor: "{colors.flap-black}"
    textColor: "{colors.ink}"
    rounded: "{rounded.xs}"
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

Workbench is a signal box. A run is a train on its route: the departure board says what runs, the mimic panel shows where it is, the train graph shows where the time went. Dark is the board itself, matte flap black on brushed steel with white paint. Light is a white enamel panel with black paint. There are exactly two themes, chosen in the app.

The system is dense and instrument-like: condensed painted caps, mono numerals, small corners, one-pixel bevels, and colour that means state and nothing else. It refuses the dark dev-tool dashboard of cards with one neon accent.

**Key Characteristics:**
- Four state colours, each with one meaning, in both themes.
- Split-flap cells for status words, matte black in both themes.
- The run view is a mimic panel: stage sections, name plates, track, trains, signals, sidings.
- Motion marks a live change only. Nothing animates on load.
- Copy is plain, in ASD-STE100 style.

## Colors

A neutral steel-and-enamel ground carrying four signal colours that mean state, never decoration.

### Primary
- **Signal Amber** (accent): an agent is working. Also the primary action button, the focus ring, the caret, meters and the live train. Text on amber uses on-accent near-black.

### Secondary
- **Calling-On Blue** (human): waiting for you. Your-turn signal aspect, the person mark, the your-turn plate, train and button, the "needs you" pill and row tint.

### Tertiary
- **Danger Red** (danger): a step failed. Failed plate, track, lamp, timeline dot.
- **Lamp Green** (done) with **White Paint** (paint): done. Track turns to paint (white in dark, black in light) once a block is cleared; the plate lamp turns green.

### Neutral
- **Board Ground / Chrome / Panel / Sunk**: page, sidebar housing, panels, recessed wells (chips, segmented controls, status chip).
- **Enamel / Enamel-2 / Plate**: the mimic panel face, its stage sections, and the name plates.
- **Ink / Ink-2 / Ink-3**: primary, secondary, tertiary text. **Rule / Rule-2**: hairlines and stronger edges. **Track**: unlit track ahead.
- Light theme swaps every neutral and darkens each signal colour for contrast (see `light-*` tokens); meanings do not change.

### Named Rules
**The One Meaning Rule.** Amber = agent working, blue = waiting for you, red = failed, white track / green lamp = done. No colour appears for decoration. Text on a tint uses the `-text` variant, never the raw signal colour.

**The Project Bullet Rule.** A project's own colour (proj-1..4) marks only its bullet. Tracks and progress always use the state colours.

## Typography

**Display Font:** Saira Condensed (600, 700), fallback Saira Semi Condensed
**Body Font:** Saira Semi Condensed (400 to 700), fallback system sans
**Label/Mono Font:** JetBrains Mono (400 to 600)

**Character:** Painted board lettering for anything you scan; a narrow humanist body for sentences; mono for every number, path and time.

### Hierarchy
- **Display** (700, 28px, 1.05, caps): run and page titles.
- **Title** (700, 14px, 0.12em, caps): panel headings ("Your turn", "Files changed").
- **Label** (600 to 700, 10.5 to 12px, 0.08 to 0.18em, caps): buttons (13.5px, 0.07em), KPI captions, table heads, stage-section names engraved on the panel, siding labels.
- **Body** (400, 14px, 1.45, tabular figures): sentences, descriptions.
- **Numeral** (mono 600, 17px for KPIs, 22px for timeline figures, 11px on plates and ticks): cost, tokens, durations, counts.

### Named Rules
**The Painted Caps Rule.** Headings, buttons, plate names and labels are condensed caps. Sentences stay sentence case in the body face.

**The Mono Numbers Rule.** Every number, time, cost and path is JetBrains Mono with tabular figures, so columns of figures do not jitter on live updates.

## Layout

A fixed sidebar (chrome housing) and a content column. The run view's first viewport: flap status chip and run numbers on top, the mimic panel full width, then Your turn or the step panel beneath in a row of panels. Home is a departures board: one flush list of line rows (14px 18px padding, hairline between rows), not separate cards.

**The Map Never Squeezes Rule.** Below a 1180px container the mimic panel keeps an 840px minimum and scrolls inside its card. The timeline keeps a 640px minimum.

## Elevation & Depth

Flat, built from tone and hairlines. Panels carry a one-pixel top bevel (`--bevel`, an inset light line). The mimic panel and timeline are recessed: an inset hairline plus an inner shadow. Lit things glow: lamps and trains get a small coloured drop-shadow in their own signal colour. Only floating layers (hover cards, toasts) use the float shadow.

**The Bevel Not Shadow Rule.** Surfaces at rest get a bevel, not a drop shadow. Selected segmented buttons rise with bevel plus a 1px shadow; buttons sink 1px while held.

## Shapes

Small, machined corners: 2px for flap cells, pills, chips and keys; 3px for buttons, nav items, status chip and segmented controls; 4px for wells; 6px for panels, the line board, the mimic panel and toasts. Track ends are butt, track joins round. Icons are stroked line drawings in a 12px box, never filled.

## Components

### Buttons
- **Shape:** painted plates, 3px corners, 34px high, condensed caps 13.5px with 0.07em tracking, bevel.
- **Default:** panel fill, rule-2 edge; hover sinks to sunk fill; active translates 1px down.
- **Primary:** amber fill, near-black text. At your turn the act button is blue with on-human text.
- **Disabled:** 45% opacity, no movement.

### Segmented control
Sunk well with 2px padding; options in condensed caps 12px; the pressed option is a raised panel with bevel. Used for Map/Timeline, Topology/Time, Plain/Duration/Cost.

### Status chip (signature)
A sunk 36px chip: a lamp, a flap word ("YOUR TURN", "RUNNING"), "at", the flap station name, then the plain sentence. Edge and lamp take the state colour; the your-turn lamp blinks.

### Split-flap cell (signature)
One cell per character, 0.74em by 1.34em, 2px corners, top half lighter than the bottom with a black split line, inset highlight and a 1px black outline. Cells are matte black in **both** themes, as on a real board. Letter tones: amber, blue, red, green, dim. Screen readers read the plain text; cells are decoration.

### Mimic panel (signature: the run map)
- **Stage sections:** enamel-2 panels with an engraved caps label at the bottom left and a done count in mono at the right, over a thin progress rule that fills green. The section edge takes amber while an agent works in it, blue while it waits for you.
- **Name plates:** plate fill, rule-2 edge, caps name, a lamp at the left, a mono sub-line (time, "Your turn", type). Running: amber edge and lamp. Your turn: blue edge, blue-tinted fill, blinking lamp. Failed: red edge, red tint, red text. Done: green lamp.
- **Track:** dark ahead; white paint once done; amber marching dashes on the block an agent works; blue marching dashes at your signal; red when failed.
- **Signals and person mark:** a step that needs you (gate, input) stands behind a signal post with a head and an aspect lamp, and a person mark above the plate. The aspect blinks blue at your turn and goes green when done.
- **Trains:** one small amber block (blue at your turn) with a mono label per live block, glowing in its colour; trains glide to the next block when the run moves on.
- **Sidings:** a send-back loop is a dotted siding labelled "SEND BACK"; while it is worked it turns amber and its dashes run backwards.
- **Legend:** short coloured bars (Done, Agent working, Your task, Failed, Ahead) beside the toolbar.

### Timeline (signature: the train graph)
A Marey chart: stations down the left (caps names; yours in blue text), time along the bottom with mono ticks. Each stretch of work is a 7px round-capped bar on its row: white paint done, amber running, blue waiting for you, ink-3 stopped, red dot where it failed. Vertical links show where the run went next; a send-back climbs as an amber dashed link; idle gaps are dotted. An amber "now" line marks the present. Above it, four mono figures in sunk wells: run time, agents working, waiting for you, sent back (red when non-zero).

### Line rows (home)
Rows on one board: project bullet, caps project name with mono path, a flap status word plus a plain line, a route strip (mini track with state-coloured stops). A row that needs you takes the blue tint.

### Motion
- **The Live Change Only Rule.** Things move only when the run changes while you watch: a flap cell turns (0.28s, staggered 22ms per cell) only when its character changes after first render; a plate is stamped and pings a ring when it finishes; a failed plate shakes once with a red ring; the next track draws in; trains glide (0.7s). Nothing animates on load. Ongoing motion is limited to the marching dashes on live track and the blinking your-turn lamp.
- **The Reduced Motion Rule.** Under `prefers-reduced-motion: reduce` all transitions and animations stop, including flap turns and the blinking lamp. State stays readable from colour and text alone.
- Theme change is a lamp change: a 0.3s colour crossfade, never a flash.

## Do's and Don'ts

### Do:
- **Do** keep each signal colour to its one meaning in both themes (The One Meaning Rule).
- **Do** set headings, buttons, plate names and labels in Saira Condensed caps, and every number in JetBrains Mono.
- **Do** keep flap cells matte black in light theme too.
- **Do** show your steps with a signal and the person mark, and send-backs as a siding.
- **Do** animate only on live change, and honour reduced motion.
- **Do** write copy in ASD-STE100 style: short active sentences, one idea per sentence, one term per thing (pipeline, step, station, stage, gate, check, run, "Your turn").

### Don't:
- **Don't** use amber, blue, red or green for decoration, branding or emphasis.
- **Don't** use a project's colour on track or progress.
- **Don't** turn a flap cell on first render or on a re-render that does not change its character.
- **Don't** use corners above 6px or drop shadows on resting surfaces.
- **Don't** squeeze the mimic panel below 840px; scroll it inside its card.
