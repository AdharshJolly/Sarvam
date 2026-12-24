/** Words and small calculations for the papers of an academic run (CL-41). No React here. */
import type { Claim, EvidenceStrength, Paper, StudyCard } from "@contracts/types";
import type { Tone } from "../components/ui/chips";
import { humanise } from "./format";

export type PaperGroup = "read" | "unread" | "excluded";

/** The three piles a reader thinks in, whatever step a paper is at. */
export function groupOf(p: Paper): PaperGroup {
  if (p.screening === "excluded") return "excluded";
  return p.read_depth === "full_text" || p.read_depth === "abstract_only" ? "read" : "unread";
}

/** `Smith et al. 2020`, as in the report. The first author's family name comes before the comma. */
export function shortName(p: Paper): string {
  const names = (p.authors ?? []).map((a) => (a.split(",")[0] ?? "").trim()).filter(Boolean);
  const year = p.year ?? "n.d.";
  if (names.length === 0) {
    const words = p.title.split(/\s+/);
    return `${words.slice(0, 5).join(" ")}${words.length > 5 ? "..." : ""} ${year}`;
  }
  if (names.length === 1) return `${names[0]} ${year}`;
  if (names.length === 2) return `${names[0]} and ${names[1]} ${year}`;
  return `${names[0]} et al. ${year}`;
}

/** Where it appeared; the year is part of the study's name beside it. */
export function publicationLine(p: Paper): string {
  const parts = [p.venue || "No journal named"];
  if (p.version === "preprint") parts.push("preprint, not peer reviewed");
  return parts.join(", ");
}

export function designText(p: Paper): string {
  if (!p.design || p.design === "unknown") return "Design not stated";
  const words = humanise(p.design).replace(/^(cross|case) (sectional|control)$/, "$1-$2");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function depthText(p: Paper): string {
  if (p.read_depth === "full_text") return "Read in full";
  if (p.read_depth === "abstract_only") return "Abstract only";
  return "Not read";
}

/** A warning a reader must see before trusting the paper, or null. */
export function paperWarning(p: Paper): { text: string; tone: Tone } | null {
  switch (p.retraction) {
    case "retracted":
      return { text: "Retracted. Not used as evidence.", tone: "bad" };
    case "concern":
      return { text: "Under an expression of concern. Not used as evidence.", tone: "bad" };
    case "corrected":
      return { text: "Corrected after publication.", tone: "warn" };
    case "unchecked":
      return groupOf(p) === "read" ? { text: "Could not be checked for a retraction.", tone: "warn" } : null;
    default:
      return null;
  }
}

const CARD_LABELS: ReadonlyArray<[Exclude<keyof StudyCard, "sample_size">, string]> = [
  ["aim", "Aim"],
  ["sample", "Who or what was studied"],
  ["setting", "Setting"],
  ["method", "Method"],
  ["comparison", "Compared with"],
  ["outcome", "What was measured"],
  ["result", "Main result"],
  ["uncertainty", "Uncertainty"],
  ["limitations", "Limits the authors state"],
  ["funding", "Funding and interests"],
  ["data_source", "Data"],
];

export interface CardRow {
  label: string;
  value: string;
  quote: string;
}

/** The study card as rows; a field the paper does not state is left out here and counted below. */
export function cardRows(card: StudyCard | null | undefined): { rows: CardRow[]; missing: string[] } {
  const rows: CardRow[] = [];
  const missing: string[] = [];
  for (const [key, label] of CARD_LABELS) {
    const f = card?.[key];
    if (f) rows.push({ label, value: f.value, quote: f.quote });
    else missing.push(label.toLowerCase());
  }
  return { rows, missing };
}

export const STRENGTH_TEXT: Record<EvidenceStrength["strength"], { label: string; tone: Tone }> = {
  high: { label: "High", tone: "ok" },
  moderate: { label: "Moderate", tone: "ok" },
  low: { label: "Low", tone: "warn" },
  very_low: { label: "Very low", tone: "warn" },
  none: { label: "No evidence", tone: "bad" },
};

/** Same rule as `disputed` in backend/scholar/judge.py: a quarter of the studies point another way,
 * a mixed result counting half. */
export function isDisputed(s: EvidenceStrength): boolean {
  const sides = [s.studies_for ?? 0, s.studies_against ?? 0, s.studies_no_effect ?? 0];
  const total = sides.reduce((a, b) => a + b, 0) + (s.studies_mixed ?? 0);
  const apart = total - Math.max(...sides) - 0.5 * (s.studies_mixed ?? 0);
  return total >= 2 && apart >= Math.max(1, 0.25 * total);
}

export const SIDES: ReadonlyArray<{ stance: NonNullable<Claim["stance"]>; label: string }> = [
  { stance: "for", label: "Supports it" },
  { stance: "against", label: "Contradicts it" },
  { stance: "no_effect", label: "Finds no effect" },
  { stance: "mixed", label: "Mixed results" },
];

/** Files of a finished review, in the order most people want them. */
export const REVIEW_FILES = [
  { name: "review.docx", label: "Word document" },
  { name: "evidence.csv", label: "Evidence table (CSV)" },
  { name: "references.bib", label: "References (BibTeX)" },
  { name: "references.ris", label: "References (RIS, for Zotero or EndNote)" },
  { name: "papers.csv", label: "All papers found (CSV)" },
  { name: "method.md", label: "Search method" },
  { name: "review.md", label: "Markdown" },
] as const;
