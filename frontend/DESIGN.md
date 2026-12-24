---
name: Sarvam
description: Research that knows when it isn't done. A quiet reading page with its evidence one click away.
colors:
  brand: "#2438b8"
  brand-dark: "#8da0ff"
  on-brand: "#ffffff"
  on-brand-dark: "#0f1115"
  bg: "#fcfcfd"
  bg-dark: "#0f1115"
  surface: "#ffffff"
  surface-dark: "#161920"
  surface-2: "#f3f4f7"
  surface-2-dark: "#1f232c"
  text: "#14171f"
  text-dark: "#eceef3"
  text-muted: "#565d6d"
  text-muted-dark: "#a0a8b8"
  hairline: "#e3e6ec"
  hairline-dark: "#282d38"
  border-strong: "#8b93a3"
  border-strong-dark: "#6b7485"
  ok-fg: "#007a51"
  ok-bg: "#e6f8f2"
  warn-fg: "#8a5300"
  warn-bg: "#fef8e9"
  bad-fg: "#c5221f"
  bad-bg: "#fee9ea"
  info-fg: "#0369a1"
  info-bg: "#e8f5fd"
  print-ink: "#000"
  print-paper: "#fff"
typography:
  display:
    fontFamily: "Archivo, sans-serif"
    fontSize: "3.75rem"
    fontWeight: 700
    lineHeight: 1.05
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Archivo, sans-serif"
    fontSize: "2.25rem"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.025em"
  body:
    fontFamily: "Archivo, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Archivo, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 600
    lineHeight: 1.43
  report:
    fontFamily: "Newsreader, Georgia, serif"
    fontSize: "1.125rem"
    fontWeight: 400
    lineHeight: 1.625
rounded:
  sm: "4px"
  md: "8px"
  card: "10px"
  lg: "12px"
  full: "999px"
spacing:
  xs: "8px"
  sm: "12px"
  md: "16px"
  lg: "24px"
  xl: "40px"
  section: "96px"
---

# Design System: Sarvam

## Overview

Sarvam is read before it is operated. The page is close to white (or close to black), text is large
enough to read for ten minutes, and colour appears only where it says something about the evidence. Screens,
behaviour and components are described in `docs/design/MASTER.md`; this file is the visual summary.

## Colors

- **Ultramarine** (`brand`): the main action, the current view and links. Nothing decorative.
- **Green, amber, red** (`ok`, `warn`, `bad`): how well something is supported. Always with an icon and words.
- **Neutrals** carry everything else. Raw hex lives only in `tokens.css`.

## Typography

- **Archivo** for the interface: headings at 700 with tight tracking, labels at 600, text at 400.
- **Newsreader** for what is read as prose: the report and the stored passages.
- **Fira Code** for ids only.
- Never below 14px. Prose at most 75 characters wide.

## Elevation

Flat. Hairlines and space separate content; only drawers, dialogs and menus cast a shadow.

## Components

- **Buttons:** 8px corners. One primary per screen; the rest are outlined.
- **Cards:** only for things that can be selected, or one example on the landing page. Never nested.
- **Segmented control:** switches between views of the same data.
- **Survey diagram:** three lines that meet at one point, or do not. Landing page only.

## Do's and Don'ts

- **Do** label every made-up figure on a public page "Illustrative".
- **Do** put the answer before the machinery that made it.
- **Don't** add coloured side stripes, gradient text, small capitals above headings, or icon tiles.
- **Don't** use monospace to look technical, or show a stored state name without its plain words.
- **Don't** invent customers, metrics or testimonials.
