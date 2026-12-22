# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Analysts and consultants who write research briefs for clients or decision-makers. They work under scrutiny: every claim in a brief has to be defensible. Their job on the landing page is to decide whether Sarvam's output is trustworthy enough to put their name on.

## Product Purpose

Sarvam is an evidence-first autonomous research agent. It turns difficult business and technical questions into briefs where every claim links to a stored passage and a verbatim quote, and it stops, saying the evidence is insufficient, when coverage, conflicts or challenge outcomes do not support a conclusion. Success is a brief an analyst can defend line by line, or an honest "not done" with the gaps named.

## Positioning

Research that knows when it isn't done. Three mechanisms a neighbouring AI research tool could not truthfully copy:

1. The stop decision is code, a pure function of stored coverage, conflicts and challenge outcomes, not model confidence.
2. The quote guard: no claim exists without a stored passage and a verbatim quote found in it. Citations come from stored IDs, never model-typed URLs.
3. Independence and conflict checks: sources are collapsed into independent clusters and numeric conflicts are surfaced, not averaged away.

## Operating Context

Visitors arrive from a link, then either sign in (hash routes `#/signin`, `#/register`) to reach the research workspace (`#/workspace`) or leave. The product has live runs and replayed recordings; a replayed run is never presented as live.

## Capabilities and Constraints

- Stack: React, Vite, TypeScript strict, Tailwind v4, Bun only.
- Hash-based router; auth via `useAuth()`; backend health via `api.health()`.
- Terminology: "Sarvam" for the product; "ResearchOps" only for the challenge domain.
- Legal pages exist: privacy, terms, cookies.

## Brand Commitments

Name: Sarvam. Tagline: "Research that knows when it isn't done." No other binding visual commitments; the current palette is a generic default and may be replaced.

## Evidence on Hand

- Real app screenshots can be captured from the running workspace (coverage matrix, report, timeline).
- Canonical recorded run `canon-r6` exists in `cache/recorded/`, but the user chose to treat landing content as illustrative only. Any example on the page must be labelled illustrative.
- Absent: testimonials, customers, benchmarks, pricing. Do not fabricate them.

## Product Principles

1. Show the mechanism, not adjectives: the stop decision, quote guard and conflicts are the proof.
2. Admit limits: "insufficient" is a feature and the page may say so plainly.
3. Never present illustrative content as real or replay as live.
4. One clear path: sign in and start a research inquiry.

## Accessibility & Inclusion

Keyboard-reachable navigation, visible focus, and sufficient contrast in both light and dark themes (the app has a theme toggle). Respect reduced motion.
