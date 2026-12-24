# Sarvam design system (MASTER)

Source of truth for how the Sarvam interface looks and behaves. If this file and the code disagree,
fix whichever is wrong in the same change. `frontend/DESIGN.md` holds the visual tokens in short form;
wording rules are in `plain-language.md`.

Code: tokens in `frontend/src/styles/tokens.css`, primitives in `components/ui/`, theme in `lib/theme.ts`.

## 1. Principles

1. **The answer first.** A run opens on its report. The verdict (how far to trust it) sits beside it.
2. **Every number opens its evidence.** Citations, counts and key points are controls, not decoration.
3. **State is colour + icon + word**, never colour alone. Amber, green and red mean state and nothing else.
4. **Plain words.** Stored state names (GREEN, INSUFFICIENT) appear only with "Show technical terms" on.
5. **Quiet page.** Hairlines and space separate things. A box is used only for something you can select or type in.

## 2. Colour

All colour is a semantic token (`bg-surface`, `text-text-muted`, `border-border-strong`). Raw hex appears
only in `tokens.css`. `src/design/tokens.test.ts` fails on a class that names a missing token.

| Token | Light | Dark | Use |
|---|---|---|---|
| `brand` | `#2438b8` | `#8da0ff` | The main action, the current view, links |
| `bg` | `#fcfcfd` | `#0f1115` | Page (also the browser `theme-color`) |
| `surface` | `#ffffff` | `#161920` | Header, inputs, selectable cards, drawers |
| `surface-2` | `#f3f4f7` | `#1f232c` | Quoted passages, switch tracks, hover |
| `text` | `#14171f` | `#eceef3` | Text |
| `text-muted` | `#565d6d` | `#a0a8b8` | Secondary text |
| `border-hairline` | `#e3e6ec` | `#282d38` | Dividers only |
| `border-strong` | `#8b93a3` | `#6b7485` | Edges of controls |

Status families `ok`, `warn`, `bad`, `info` each have `-fg`, `-bg` and `-border`. Text pairs are at least
4.5:1 and control edges at least 3:1 in both themes. Print always uses the light colours.

## 3. State language

The mapping from a stored state to icon, words and colour lives in `components/ui/chips.ts`. Add states
there, not in components. `StateChip` renders it; `TONE_TEXT` gives the text colour alone.

## 4. Type

| Role | Utility | Font | Use |
|---|---|---|---|
| Interface | `font-sans` (default) | Archivo | Everything that is not read as prose |
| Reading | `font-display` | Newsreader | Report text and stored passages |
| Identifiers | `.mono` | Fira Code | Claim, source and run ids only |

Fonts are self-hosted, because a replay must work offline. Nothing is smaller than 14px. Prose is at
most 65 to 75 characters wide. Numbers that change or line up use `.tabular`.

## 5. Shape and depth

Radius: 10px for cards and controls that hold content (`rounded-card`), 8px for buttons and inputs, full
for chips. Only drawers, dialogs and menus have a shadow (`shadow-elevation`). No coloured side stripes,
gradient text, small capitals above headings, or cards inside cards.

## 6. Components (`components/ui/`)

`Button` (primary, secondary, ghost, danger), `Card`, `Input`, `Segmented` (two to four views of the same
data), `Tabs`, `Dialog` (centre, or a drawer from an edge; modal or docked), `Banner`, `EmptyState`,
`StateChip`, `Badge`, `Meter`, `Skeleton`, `Tooltip`, `Brand`, `Icon`. Icons come from the registry in
`Icon.tsx`; an icon that stands alone needs a label. Controls are at least 44px on touch screens.

## 7. Shell and screens

- **Header:** brand, New research, History, and the account menu (theme, account, sign out).
- **Run page:** the question as the only `<h1>`; a line with LIVE or REPLAY, date, time and cost, sources and
  the activity log; then five views: **Answer** (`#/run/<id>`, the default), **Coverage** (`/matrix`),
  **Evidence** (`/evidence`), **Conflicts** (`/conflicts`), **Challenges** (`/challenge`). Below 768px the views
  are a bottom bar, and only open disagreements show a number there.
- **Answer:** contents on the left, report in the middle, verdict on the right. Narrower pages drop the
  contents, then move the verdict below the report with a link to it at the top. Sections used for
  looking things up are folded at the end. While a run is going, this view shows its ten steps, what it
  is doing, the statements found so far, and what it has used.
- **Coverage:** one group per topic, one selectable card per key point, or a table. Details open beside it.
- **Evidence:** statements, sources, or the search plan, with search and a key point filter.
- **Evidence drawer:** statement, verdict, the stored passage with its quote marked, the source. Docked from
  1280px (the page makes room), modal below.
- **Literature reviews (CL-41):** same views. Evidence lists papers (read, relevant but not read, left out) with
  their study details; Conflicts shows the points where studies disagree; the drawer shows the paper; the
  research files are under the verdict.
- **Adding papers (CL-46):** a small button above the papers list opens the form; unread papers can be chosen in the list. While they are read the earlier report stays on screen under a notice.
- **Ask (CL-47):** the third destination in the header, the same panel as in a run, over all research.
- **Run details**, **Activity log** and **Ask or search** are drawers opened from the line under the question.
- **Sign in, register, gates** share `auth/AuthLayout`.
- **Landing:** states the promise, shows a report excerpt, lets the visitor try the quote rule on a real
  check, and lists the limits. Every made-up figure is labelled "Illustrative".

## 8. Behaviour

- In-page links use `onAnchorClick(id)` or `jumpTo(id)` from `lib/anchor.ts`; the URL hash belongs to the router.
- One polite live region announces the current step.
- Motion marks a change (a drawer, a step, a cell) in 120 to 320 ms and is off under `prefers-reduced-motion`.
- The theme choice (system, light, dark) is applied before first paint by a script in `index.html` that
  mirrors `lib/theme.ts`; `theme.test.ts` keeps them in step.
- A replayed run is always labelled as a replay.

## 9. Check before merging

390, 768, 1024 and 1440 px, light and dark: no sideways scroll, no console errors, one `<h1>`, one
`<main>`, every control named, keyboard order sensible, and the report printable.
