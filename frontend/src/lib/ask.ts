/** Words and small helpers for asking and searching finished research (CL-44). No React here. */
import type { ResearchAnswer, RunStatus, Mode, SearchHit } from "@contracts/types";
import type { ChipSpec } from "../components/ui/chips";
import type { QuoteSegment } from "./quote";

export const COVERED: Record<ResearchAnswer["covered"], ChipSpec> = {
  yes: { icon: "CheckCircle", label: "Answered from this research", tone: "ok" },
  partly: { icon: "AlertTriangle", label: "Partly covered", tone: "warn" },
  no: { icon: "Minus", label: "Not covered", tone: "muted" },
};

export const HIT_GROUPS: ReadonlyArray<{ kind: SearchHit["kind"]; title: string }> = [
  { kind: "statement", title: "Checked statements" },
  { kind: "passage", title: "In the text" },
  { kind: "paper", title: "Found but not read" },
];

/** Why a question cannot be put to this run now, or null when it can. */
export function askBlocked(mode: Mode | undefined, status: RunStatus | undefined): string | null {
  if (mode === "REPLAY") return "This is a recorded demo. You can search its evidence, but questions need live research.";
  if (status === "queued" || status === "running") return "You can ask once the research has finished. Search works now.";
  return null;
}

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Splits text so that every word starting with one of `terms` can be marked. */
export function markTerms(text: string, terms: readonly string[]): QuoteSegment[] {
  const parts = terms.filter(Boolean).sort((a, b) => b.length - a.length).map((t) => escape(t).replace(/\s+/g, "\\s+"));
  if (parts.length === 0) return [{ text, mark: false }];
  const re = new RegExp(`(?<![\\p{L}\\p{N}])(?:${parts.join("|")})[\\p{L}\\p{N}]*`, "giu");
  const out: QuoteSegment[] = [];
  let at = 0;
  for (const m of text.matchAll(re)) {
    if (m.index > at) out.push({ text: text.slice(at, m.index), mark: false });
    out.push({ text: m[0], mark: true });
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push({ text: text.slice(at), mark: false });
  return out;
}

const EXCERPT = 280;

/** The part of a long passage around its first marked word, cut at spaces. */
export function excerpt(text: string, terms: readonly string[]): string {
  if (text.length <= EXCERPT) return text;
  const first = markTerms(text, terms);
  const before = first[0]?.mark === false && first.length > 1 ? first[0].text.length : 0;
  let start = Math.max(0, before - 90);
  if (start > 0) start = text.indexOf(" ", start) + 1;
  let end = Math.min(text.length, start + EXCERPT);
  if (end < text.length) end = Math.max(start + 1, text.lastIndexOf(" ", end));
  return `${start > 0 ? "... " : ""}${text.slice(start, end)}${end < text.length ? " ..." : ""}`;
}
