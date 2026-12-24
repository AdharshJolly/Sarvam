/** Words and rules for adding papers to a finished review (CL-46). No React here. */
import type { Paper, PapersReadPayload, Run } from "@contracts/types";
import type { Tone } from "../components/ui/chips";

export const MAX_ADDED = 5; // PapersAdd.paper_ids and .links
export const MAX_FILE_BYTES = 25 * 1024 * 1024;

export type Addable = "read" | "file" | null;

/** What a reader can do about one paper: have it read, give its full text, or nothing. */
export function addable(p: Paper): Addable {
  if (p.retraction === "retracted" || p.retraction === "concern") return null;
  if (p.read_depth === "abstract_only") return "file";
  return p.read_depth === "full_text" ? null : "read";
}

/** Papers can be added to a finished live literature review. */
export function canGrow(run: Run | null): boolean {
  return run?.research_type === "academic" && run.mode === "LIVE" && run.status === "completed";
}

export function fileProblem(file: { name: string; size: number }): string | null {
  if (!/\.pdf$/i.test(file.name)) return "Only PDF files can be read.";
  if (file.size > MAX_FILE_BYTES) return "The file is larger than 25 MB.";
  return null;
}

/** What to tell the reader once the added papers were dealt with. */
export function growthMessage(g: PapersReadPayload): { tone: Tone & ("ok" | "warn" | "bad"); text: string } {
  const read = g.read ?? 0;
  const papers = `${read} added ${read === 1 ? "paper was" : "papers were"} read`;
  if (g.failure && g.report_version) return { tone: "warn", text: `${papers} and the review was updated, but not everything finished: ${g.message}` };
  if (g.failure) return { tone: "bad", text: `The review was not updated: ${g.message}. The earlier version is unchanged.` };
  if (g.report_version) return { tone: "ok", text: `${read > 0 ? papers : "The added papers were finished"}, and the review was written again.` };
  return { tone: "warn", text: "None of the added papers could be read, so the review is unchanged." };
}
