---
name: Sarvam
description: Research that knows when it isn't done. A surveyor's field sheet where independent bearings cross at a fix, or leave no fix.
colors:
  brand: "#2438b8"
  brand-dark: "#8da0ff"
  on-brand: "#ffffff"
  on-brand-dark: "#0b0f1a"
  brand-tint: "#e4e8fb"
  brand-tint-dark: "#151d3d"
  sheet-bg: "#f4f6f8"
  sheet-bg-dark: "#0b0f1a"
  surface: "#ffffff"
  surface-dark: "#121829"
  surface-2: "#eaeef3"
  surface-2-dark: "#1b2338"
  ink: "#12161c"
  ink-dark: "#eef1f7"
  ink-muted: "#4a5565"
  ink-muted-dark: "#9aa4b8"
  hairline: "#dde2ea"
  hairline-dark: "#232c42"
  rule-strong: "#c4ccd8"
  rule-strong-dark: "#34405c"
  no-fix-fg: "#c5221f"
  no-fix-fg-dark: "#f87171"
  no-fix-bg: "#fee9ea"
  no-fix-bg-dark: "#310709"
  no-fix-border: "#fba6ab"
  no-fix-border-dark: "#7a1117"
  ok-fg: "#007a51"
  ok-bg: "#e6f8f2"
  warn-fg: "#a16207"
  warn-bg: "#fef8e9"
  info-fg: "#0369a1"
  info-bg: "#e8f5fd"
typography:
  display:
    fontFamily: "Archivo, Fira Sans, sans-serif"
    fontSize: "3.75rem"
    fontWeight: 700
    lineHeight: 1.05
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Archivo, Fira Sans, sans-serif"
    fontSize: "2.25rem"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.025em"
  title:
    fontFamily: "Archivo, Fira Sans, sans-serif"
    fontSize: "1.125rem"
    fontWeight: 700
    lineHeight: 1.5556
    letterSpacing: "-0.025em"
  body:
    fontFamily: "Fira Sans, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.625
  body-lead:
    fontFamily: "Fira Sans, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "1.125rem"
    fontWeight: 400
    lineHeight: 1.625
  label:
    fontFamily: "Fira Sans, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 600
    lineHeight: 1.43
  report:
    fontFamily: "Georgia, Newsreader, serif"
    fontSize: "1.125rem"
    fontWeight: 400
    lineHeight: 1.625
rounded:
  sm: "4px"
  md: "8px"
  lg: "12px"
  card: "1.3rem"
spacing:
  xs: "8px"
  sm: "12px"
  md: "16px"
  lg: "24px"
  xl: "40px"
  section: "64px"
components:
  button-primary:
    backgroundColor: "{colors.brand}"
    textColor: "{colors.on-brand}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "12px 24px"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "12px 20px"
  button-secondary-hover:
    backgroundColor: "{colors.surface-2}"
  nav-cta:
    backgroundColor: "{colors.brand}"
    textColor: "{colors.on-brand}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "8px 16px"
  figure-card:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: "24px"
  no-fix-notice:
    backgroundColor: "{colors.no-fix-bg}"
    textColor: "{colors.no-fix-fg}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "12px 16px"
---

# Design System: Sarvam

## Overview

**Creative North Star: "The Triangulation Field Sheet"**

Sarvam looks like a surveyor's field sheet. A pale, gridded ground carries thin ink bearings drawn from labelled stations (Source A, B, C). When independent bearings cross at one point, that point is marked in ultramarine and named "Fix". When they do not cross, the sheet shows a dashed error segment in the failure red and says "No fix". The visual system exists to make that one distinction legible: agreement is the only thing that earns the brand color.

The landing page is calm, ruled and quiet. Sections are separated by hairlines rather than boxes or shadows; headings are heavy and tight; body copy is plain and muted; the single illustrative diagram carries the story. Everything on the marketing surface that is not real data is labelled "Illustrative". The workspace behind it reuses the same tokens at higher density.

**Key Characteristics:**
- Flat, hairline-ruled sheet; no shadows on the landing surface.
- Ultramarine is reserved for agreement (fix point, primary action, quote highlight); red is reserved for failure to agree.
- Heavy grotesque headings (Archivo 700) over a humanist body (Fira Sans); a serif only where a report is read.
- Light and dark themes are both first-class and share one semantic token set.
- Motion is a single draw-in of the bearings, then stillness.

## Colors

A cool, near-monochrome ink-on-paper palette with one ultramarine accent and one failure red.

### Primary
- **Ultramarine Fix** (`brand`, #2438b8; dark theme `brand-dark`, #8da0ff): the primary action fill, the Fix marker and label in the diagram, the quote block's left rule and highlight tint (20% alpha), text selection, and focus outlines. In dark theme it flips to a light periwinkle with `on-brand-dark` (#0b0f1a) text.
- **Brand Tint** (`brand-tint`, #e4e8fb; dark #151d3d): the quiet accent surface used by the app shell (accent / sidebar-accent), not by the landing sections.

### Secondary
- **No-Fix Red** (`no-fix-fg` #c5221f, dark #f87171, with `no-fix-bg` and `no-fix-border` pairs): the dashed error segment and "No fix" label in the miss diagram and the "Insufficient evidence" notice. It means one thing: sources do not cross.

### Neutral
- **Cool Paper** (`sheet-bg`, #f4f6f8; dark `sheet-bg-dark`, #0b0f1a): page ground.
- **Sheet White** (`surface`, #ffffff; dark #121829): figure cards.
- **Pencil Wash** (`surface-2`, #eaeef3; dark #1b2338): hover fill for secondary buttons and skeletons.
- **Field Ink** (`ink`, #12161c; dark `ink-dark`, #eef1f7): headings, bearing lines, station rings.
- **Graphite** (`ink-muted`, #4a5565; dark #9aa4b8): body paragraphs, captions, station labels.
- **Grid Hairline** (`hairline`, #dde2ea; dark #232c42): the field-sheet grid and section dividers.
- **Strong Rule** (`rule-strong`, #c4ccd8; dark #34405c): secondary button border.
- Status greens, ambers and blues (`ok-*`, `warn-*`, `info-*`) exist in tokens for the workspace; the landing does not use them.

### Named Rules
**The Agreement Rule.** Ultramarine marks agreement and the action that starts a defensible inquiry. It is never decoration; if nothing is being fixed, confirmed or acted on, use ink.
**The One Red Rule.** Red means "sources do not cross" or failure. Do not use it for emphasis, urgency or marketing accents.
**The Tokens-Only Rule.** Components reference semantic tokens (`bg-brand`, `text-text-muted`, `var(--color-border-hairline)`); raw hex lives only in `tokens.css`.

## Typography

**Display Font:** Archivo (with Fira Sans, sans-serif), exposed as `--font-heading`; 600 and 700 are loaded, 700 is used.
**Body Font:** Fira Sans (with system sans fallbacks), exposed as `--font-sans`; 400, 500, 600, 700 loaded.
**Report Font:** `--font-display` is declared as Georgia, then Newsreader, serif; Newsreader 400, 600, 700 are loaded.
**Mono:** Fira Code 400 to 600 is loaded; `--font-mono` resolves to Menlo and system monospace.

**Character:** A dense, engineered grotesque for claims, paired with a friendly humanist for reading. The serif appears only in the report reader, evidence drawer and run status lines, where prose is read at length.

### Hierarchy
- **Display** (700, 2.25rem / 3rem / 3.75rem at base / sm / lg, line-height 1.05, tracking -0.025em): the landing H1 only.
- **Headline** (700, 1.875rem to 2.25rem, line-height 1.25, tracking -0.025em): landing section H2s.
- **Title** (700, 1.125rem, tracking -0.025em): the "Sarvam" wordmark in the header.
- **Body** (400, 1rem, 1.625): section paragraphs in Graphite, capped at 52ch. The lead paragraph is 1.125rem.
- **Label** (600, 0.875rem): buttons, nav links, notices, figure captions (captions at weight 400).
- **Report** (400, 1.125rem, 1.625, max 70ch): report body prose.

### Named Rules
**The Two Voices Rule.** Archivo speaks in headings and the wordmark; Fira Sans speaks everything else, including diagram labels (13px station names, 14px 600 Fix / No fix). Do not set body copy in Archivo.
**The Measure Rule.** Prose never exceeds 52ch on the landing and 70ch in the report.

## Layout

A single centered column, `max-width: 1120px`, with 16px side padding (24px from sm). Content sections are two-column grids at lg (`1.05fr / 1fr`, alternating to `1fr / 1.05fr`), vertically centered, with a 64px gap (40px below lg); below lg they stack and the diagram in the second section is reordered below its text. Sections are padded 48px vertical (64px from sm), the closing call to action 56px / 80px, and are separated by a 1px hairline top border. Within a section, rhythm is 16px between heading and paragraph, 24px before secondary elements, 32px before action rows. Body line-height is 1.5 on `body`; base size 16px.

## Elevation & Depth

Flat. Depth on the landing is conveyed by hairline borders, the white-on-pale tonal step between `sheet-bg` and `surface`, and the grid itself. Shadow tokens exist for the app (`--shadow-elevation`: `0 2px 10px rgba(18,22,60,0.10), 0 1px 3px rgba(18,22,40,0.06)` light; `0 4px 20px rgba(0,0,0,0.5), 0 1px 3px rgba(0,0,0,0.4)` dark) but no landing component uses one. State feedback in the workspace uses a 3px brand ring flash and a pulsing ring on live dots, not lift.

### Named Rules
**The Flat Sheet Rule.** At rest, landing surfaces carry a hairline, not a shadow.

## Shapes

Softly squared. Buttons and the notice use 8px corners (`rounded-lg`), the figure card uses 12px (`rounded-xl`), the highlight mark uses 2px. The app-wide `--radius` token is 1.3rem and is used by app shells and cards outside the landing. The diagram is built from straight 1.75px round-capped lines, 5px station rings, and a 13px-radius ring around the fix point; the miss state's error segment is dashed (5 4). The quote block is a 2px brand left rule, not a box.

## Components

### Buttons
- **Shape:** 8px corners.
- **Primary:** brand fill, on-brand text, 600 at 14px, padding 12px 24px, trailing 16px arrow icon with 8px gap. Hover drops opacity to 0.9. Label is "Start a research inquiry" (signed out) or "Enter Research Workspace" (signed in).
- **Secondary:** transparent with 1px strong-rule border, ink text, padding 12px 20px; hover fills Pencil Wash.
- **Header CTA:** the primary fill at padding 8px 16px, beside a text "Sign in" link.
- **Focus:** 2px brand outline with 2px offset on every focusable element.

### Cards / Containers
- **Figure card:** white surface, 1px hairline border, 12px corners, 20px padding (24px from sm). Holds the claim-and-quote example.
- **Corner Style:** 12px. **Shadow:** none.

### Navigation
Header is a flex row: Archivo bold wordmark left, account links right (14px). Footer is a hairline-topped row with muted 14px legal links (underline on hover) and the theme toggle. Hash routes only.

### Survey Diagram (signature)
An SVG on a 440 by 400 field sheet: hairline grid at 80px intervals, three ink bearings from ringed stations (Source A, B, C) with muted labels. State "fix": all three bearings converge on one point, marked with a brand ring, brand dot and "Fix". State "miss": two bearings fall short of agreeing, joined by a dashed red segment labelled "No fix". Bearings draw in over 600ms (stagger 140ms, ease `cubic-bezier(0.25, 1, 0.5, 1)`), the fix or error mark fades in at 560ms over 240ms; the lower diagram waits until 40% visible. Every diagram has a title, a caption and the word "Illustrative".

### Evidence Quote
A claim in semibold ink above a blockquote with a 2px brand left rule; the verbatim quote is wrapped in a mark with brand 20% tint, semibold ink text, and a 2px brand underline offset 4px.

### No-Fix Notice
Inline block, red-pair background and border, 600 14px red text, 8px corners, with "(illustrative)" at normal weight.

## Do's and Don'ts

### Do:
- **Do** mark every non-real example on public surfaces "Illustrative".
- **Do** reserve ultramarine (#2438b8 / #8da0ff) for agreement, the primary action, and the quote highlight.
- **Do** separate sections with a 1px hairline and let the grid and whitespace do the structuring.
- **Do** draw diagrams in ink strokes (1.75px, round caps) on the hairline grid, with Fira Sans labels.
- **Do** keep text on tokens so light and dark themes both work, and honor `prefers-reduced-motion` (animations and transitions are disabled globally).
- **Do** cap landing prose at 52ch and set headings in Archivo 700 with -0.025em tracking.

### Don't:
- **Don't** use red for anything except failure to agree.
- **Don't** add shadows to landing surfaces; depth is hairline and tonal.
- **Don't** put raw hex in components; add or reuse a semantic token.
- **Don't** set body copy or labels in Archivo, or headings in Fira Sans.
- **Don't** invent customers, metrics or testimonials; PRODUCT.md records none exist.
