import { GLOSSARY } from "@contracts/glossary";
import type { CoverageState } from "@contracts/types";
import type { IconName } from "../components/ui/Icon";

export function formatUsd(v: number): string {
  return `$${v.toFixed(v < 1 ? 3 : 2)}`;
}

/** Run cost for display: a figure only when one is known; otherwise say so, never a misleading $0.000. */
export function formatRunCost(usage: { cost_usd?: number; cost_known?: boolean }): string {
  return usage.cost_known ? `≈${formatUsd(usage.cost_usd ?? 0)}` : "Cost unavailable";
}

export function formatSeconds(s: number): string {
  const total = Math.max(0, Math.round(s));
  const m = Math.floor(total / 60);
  const sec = total % 60;
  return m > 0 ? `${m}m ${sec}s` : `${sec}s`;
}

export type AgeBucket = "under 12 months" | "12 to 36 months" | "over 36 months" | "date unknown";

/** Freshness badge only; never used in scoring. */
export function ageBucket(publishedAt: string | null | undefined, now: Date): AgeBucket {
  if (!publishedAt) return "date unknown";
  const t = Date.parse(publishedAt);
  if (Number.isNaN(t)) return "date unknown";
  const months = (now.getTime() - t) / (1000 * 60 * 60 * 24 * 30.4375);
  if (months < 12) return "under 12 months";
  if (months <= 36) return "12 to 36 months";
  return "over 36 months";
}

export function domainOf(url: string): string {
  try {
    return new URL(url).hostname;
  } catch {
    return url;
  }
}

export function stateStyle(state: CoverageState): { icon: IconName; label: string; colorVar: string } {
  switch (state) {
    case "RED":
      return { icon: "XOctagon", label: GLOSSARY.coverage_state.RED.label, colorVar: "var(--color-bad-fg)" };
    case "AMBER":
      return { icon: "AlertTriangle", label: GLOSSARY.coverage_state.AMBER.label, colorVar: "var(--color-warn-fg)" };
    case "GREEN":
      return { icon: "CheckCircle", label: GLOSSARY.coverage_state.GREEN.label, colorVar: "var(--color-ok-fg)" };
  }
}

/** Only http(s) URLs may become links; anything else (javascript:, data:) is rendered as plain text. */
export function safeHref(url: string): string | undefined {
  try {
    const u = new URL(url);
    return u.protocol === "http:" || u.protocol === "https:" ? u.href : undefined;
  } catch {
    return undefined;
  }
}

const SHORT_OF_ORIGINS = /^(.*): (\d+) of the (\d+) independent origins required\.(.*)$/s;

/**
 * Display wording for a stored coverage reason. The stored text stays as the backend wrote it
 * (it is part of recorded writer prompts); only the "N of the M independent origins required"
 * case is reworded, because the leading origin count also includes partial support.
 */
export function coverageReasonText(reason: string): string {
  const m = SHORT_OF_ORIGINS.exec(reason);
  if (!m) return reason;
  const [, summary, have, need, rest] = m;
  const verb = have === "1" ? "fully supports" : "fully support";
  return `${summary}, but only ${have} ${verb} this slot; ${need} independent origins are needed.${rest}`;
}
