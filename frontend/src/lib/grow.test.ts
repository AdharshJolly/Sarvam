import { describe, expect, test } from "bun:test";
import type { Event, Paper, Run } from "@contracts/types";
import { initialView, reduceAll } from "../state/runStore";
import { addable, canGrow, fileProblem, growthMessage } from "./grow";

const paper = (x: Partial<Paper>): Paper => ({ id: "W1", run_id: "R1", title: "T", url: "", ...x });
const run = { id: "R1", question: "q", mode: "LIVE", status: "completed", research_type: "academic", started_at: "2026-12-24T00:00:00Z" } as Run;

describe("adding papers", () => {
  test("each paper offers only what can be done", () => {
    expect(addable(paper({ read_depth: "not_read" }))).toBe("read");
    expect(addable(paper({ read_depth: "abstract_only" }))).toBe("file");
    expect(addable(paper({ read_depth: "full_text" }))).toBeNull();
    expect(addable(paper({ read_depth: "not_read", retraction: "retracted" }))).toBeNull();
  });

  test("only a finished live review grows", () => {
    expect(canGrow(run)).toBe(true);
    for (const x of [{ status: "running" }, { mode: "REPLAY" }, { research_type: "market" }]) expect(canGrow({ ...run, ...x } as Run)).toBe(false);
    expect(canGrow(null)).toBe(false);
  });

  test("files are checked before they are sent", () => {
    expect(fileProblem({ name: "a.PDF", size: 10 })).toBeNull();
    expect(fileProblem({ name: "a.docx", size: 10 })).toContain("PDF");
    expect(fileProblem({ name: "a.pdf", size: 26 * 1024 * 1024 })).toContain("25 MB");
  });

  test("every outcome is said plainly", () => {
    expect(growthMessage({ read: 1, report_version: 2 }).tone).toBe("ok");
    expect(growthMessage({ read: 0 }).text).toContain("unchanged");
    expect(growthMessage({ read: 1, failure: "BLOCKED", message: "away" })).toMatchObject({ tone: "bad" });
    expect(growthMessage({ read: 1, failure: "BLOCKED", message: "away", report_version: 2 }).tone).toBe("warn");
  });

  test("the run is running while papers are read, and finished after", () => {
    const ev = (id: number, type: Event["type"], payload: object): Event => ({ id, run_id: "R1", ts: "2026-12-24T00:00:00Z", type, payload: payload as Record<string, unknown> });
    const start = { ...initialView, run };
    const during = reduceAll([ev(1, "papers.added", { titles: ["A"] })], start);
    expect(during.run?.status).toBe("running");
    expect(during.nowReason).toContain("A");
    const after = reduceAll([ev(2, "papers.read", { read: 1, report_version: 2 }), ev(3, "run.completed", {})], during);
    expect(after.run?.status).toBe("completed");
    expect(after.growth?.read).toBe(1);
  });
});
