import { plainPlurals } from "./format";
import type { Inline, ReportNode } from "./reportMarkdown";

/**
 * How the stored report is laid out on screen. The document itself is unchanged (downloads keep every
 * section in its written order); here the sections a reader looks things up in are folded away below
 * the ones they read, and lines the verdict panel already states are not repeated.
 */

const REFERENCE = new Set([
  "How to read this report",
  "Question and scope",
  "Coverage matrix",
  "Sources index",
  // Literature reviews (CL-41)
  "How this review was done",
  "Studies read",
]);

export interface NumberedNode {
  /** Position in the full document; heading ids are built from it. */
  index: number;
  node: ReportNode;
}

export interface ReportLayout {
  main: NumberedNode[];
  reference: Array<{ index: number; title: string; body: NumberedNode[] }>;
}

export function plainText(inline: Inline[]): string {
  return inline.map((n) => (n.t === "text" ? n.text : n.t === "bold" ? plainText(n.children) : "")).join("");
}

export function layoutReport(nodes: ReportNode[]): ReportLayout {
  const out: ReportLayout = { main: [], reference: [] };
  let target = out.main;
  nodes.forEach((node, index) => {
    if (node.type === "heading" && node.level <= 2) {
      const title = plainText(node.inline);
      if (REFERENCE.has(title)) {
        const section = { index, title, body: [] };
        out.reference.push(section);
        target = section.body;
        return;
      }
      target = out.main;
    }
    target.push({ index, node });
  });
  return out;
}

/** Drops what the page shows elsewhere: the title, the verdict lines and the run metadata section. */
export function screenMarkdown(markdown: string): string {
  return plainPlurals(markdown)
    .replace(/^# .*$/m, "")
    .replace(/^\*\*Assurance state:.*$/m, "")
    .replace(/^\*\*(?:Answer is solid|Enough to answer, with gaps|Not enough to answer yet)\.\*\*(?!.*\{\{).*$/m, "")
    // The same label in front of a real sentence: only the label goes.
    .replace(/^\*\*(?:Answer is solid|Enough to answer, with gaps|Not enough to answer yet)\.\*\* */m, "")
    .replace(/^Why the research stopped: .*$/m, "")
    .replace(/^## Method and run metadata[\s\S]*$/m, "");
}

export interface Finding {
  body: Inline[];
  cites: string[];
  /** Words between the citations: "older sources: 2024 [C9]; undated: [C6]". */
  note: Inline[];
  certainty: Inline | null;
}

/**
 * A finding ends with its citations, an optional note on old sources, and how certain it is. Split
 * so the sentence can be read first and checked second. Null when the item is not a finding.
 */
export function splitFinding(items: Inline[]): Finding | null {
  const certainty = items.find((n) => n.t === "certainty") ?? null;
  const first = items.findIndex((n) => n.t === "cite");
  if (!certainty || first < 1) return null;
  const tail = items.slice(first).filter((n) => n.t !== "certainty");
  const noteAt = tail.findIndex((n) => n.t === "text" && n.text.trim() !== "");
  const cites = (noteAt < 0 ? tail : tail.slice(0, noteAt)).flatMap((n) => (n.t === "cite" ? [n.id] : []));
  const note = noteAt < 0 ? [] : tail.slice(noteAt);
  // Citations in the middle of a sentence: leave it exactly as written.
  if (note[0]?.t === "text" && !note[0].text.trim().startsWith("(")) return null;
  return { body: items.slice(0, first), cites, note, certainty };
}

const CHALLENGE = /^Attack \(([^)]+)\): ([\s\S]+?) It would change the conclusion if: ([\s\S]+)$/;

export interface ChallengeLine {
  outcome: string;
  attack: string;
  changesIf: string;
}

export function splitChallenge(items: Inline[]): ChallengeLine | null {
  const m = items.every((n) => n.t === "text") ? CHALLENGE.exec(plainText(items).trim()) : null;
  return m ? { outcome: m[1] ?? "", attack: m[2] ?? "", changesIf: m[3] ?? "" } : null;
}
