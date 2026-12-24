import { describe, expect, test } from "bun:test";
import type { EvidenceStrength, Paper } from "@contracts/types";
import { cardRows, groupOf, isDisputed, paperWarning, publicationLine, shortName } from "./papers";
import { layoutReport } from "./reportSections";
import { parseReport } from "./reportMarkdown";

const paper = (over: Partial<Paper> = {}): Paper => ({
  id: "W1",
  run_id: "R1",
  title: "Sleep and the start of the school day",
  url: "https://doi.org/10.1/a",
  authors: ["Alvarez, Ana", "Brandt, Bo", "Chen, Cy"],
  year: 2020,
  screening: "included",
  read_depth: "full_text",
  retraction: "clear",
  ...over,
});
const strength = (f: number, a: number, n: number): EvidenceStrength => ({
  slot_id: "D1S1",
  strength: "low",
  studies_for: f,
  studies_against: a,
  studies_no_effect: n,
});

describe("papers", () => {
  test("names a study the way the report does", () => {
    expect(shortName(paper())).toBe("Alvarez et al. 2020");
    expect(shortName(paper({ authors: ["A, B", "C, D"] }))).toBe("A and C 2020");
    expect(shortName(paper({ authors: [], year: null }))).toBe("Sleep and the start of... n.d.");
  });

  test("a retracted paper is left out and says so, a sound one has no warning", () => {
    const bad = paper({ screening: "excluded", read_depth: "not_read", retraction: "retracted" });
    expect(groupOf(bad)).toBe("excluded");
    expect(paperWarning(bad)?.tone).toBe("bad");
    expect(paperWarning(paper())).toBeNull();
    expect(paperWarning(paper({ retraction: "unchecked" }))?.tone).toBe("warn");
    expect(publicationLine(paper({ version: "preprint" }))).toContain("not peer reviewed");
  });

  test("fields the paper does not state are named, never filled", () => {
    const { rows, missing } = cardRows({ sample: { value: "40 pupils", quote: "We enrolled 40 pupils", passage_id: "P1" } });
    expect(rows).toHaveLength(1);
    expect(missing).toContain("funding and interests");
    expect(cardRows(null).rows).toHaveLength(0);
  });

  test("the disagreement rule matches the server's", () => {
    expect(isDisputed(strength(1, 0, 1))).toBe(true);
    expect(isDisputed(strength(9, 0, 1))).toBe(false);
    expect(isDisputed(strength(3, 0, 1))).toBe(true);
    expect(isDisputed(strength(1, 0, 0))).toBe(false);
  });

  test("a review folds its method away and keeps its references in view", () => {
    const { main, reference } = layoutReport(parseReport("## Answer\n\nYes.\n\n## Studies read\n\nx\n\n## References\n\n- a"));
    expect(reference.map((r) => r.title)).toEqual(["Studies read"]);
    expect(main).toHaveLength(4);
  });
});
