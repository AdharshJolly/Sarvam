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

/** "23 Dec 2026", the one date form used across the app. */
export function formatDate(iso: string | null | undefined): string {
  const t = iso ? Date.parse(iso) : Number.NaN;
  if (Number.isNaN(t)) return "date unknown";
  return new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

export function formatDateTime(iso: string): string {
  return `${formatDate(iso)}, ${new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`;
}

/** How many source pages a coverage cell counted, from the reason stored with it. */
export function sourceCount(reason: string | undefined): number | null {
  const m = /^(\d+) sources?, \d+ origins?/.exec(reason ?? "");
  return m ? Number(m[1]) : null;
}

/** Stored names such as "market_size" as words. */
export function humanise(name: string): string {
  return name.replaceAll("_", " ");
}

/** A stored figure as words: "Battery cost: 30,000 INR per month". The name often repeats the unit, so that is dropped. */
export function figureText(c: { attribute?: string | null; value_num?: number | null; unit?: string | null; period?: string | null }): string | null {
  if (c.value_num == null) return null;
  const unit = c.unit ?? "";
  let name = sentence(c.attribute ?? "value");
  if (unit && name.toLowerCase().endsWith(` ${humanise(unit).toLowerCase()}`)) name = name.slice(0, -unit.length - 1);
  const period = c.period && c.period !== "one_time" ? ` per ${humanise(c.period)}` : "";
  return `${name}: ${c.value_num.toLocaleString()} ${humanise(unit)}`.trim() + period;
}

/** The same, with a capital first letter: "vendor_blog" reads "Vendor blog". */
export function sentence(name: string): string {
  const t = humanise(name);
  return t.charAt(0).toUpperCase() + t.slice(1);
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
  if (!m) return plainStates(reason);
  const [, summary, have, need, rest] = m;
  const verb = have === "1" ? "fully supports" : "fully support";
  return `${summary}, but only ${have} ${verb} this point; ${need} independent sources are needed.${rest}`;
}

/** Why a topic is short, in the page's words; null when every key point under it holds up. */
export function rollupText(state: CoverageState, reason: string): string | null {
  if (state === "GREEN") return null;
  return plainStates(reason).replace(/^Worst critical slot: /, "Weakest key point: ");
}

/** "1 challenge(s)" and "5 of 6 challenge(s)" as a person would write them. */
export function plainPlurals(text: string): string {
  return text.replace(/(?:(\d+)((?: [a-z]+)*? ))?([A-Za-z]+)\(s\)/g, (_, n: string | undefined, mid: string | undefined, word: string) => {
    const noun = n === "1" ? word : `${word}s`;
    return n === undefined ? noun : `${n}${mid ?? " "}${noun}`;
  });
}

/** Stored state names inside a sentence, in the words the rest of the page uses. */
export function plainStates(text: string): string {
  return plainPlurals(text).replace(/\b(GREEN|AMBER|RED)\b/g, (s) => stateStyle(s as CoverageState).label.toLowerCase());
}
