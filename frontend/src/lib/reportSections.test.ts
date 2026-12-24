import { expect, test } from "bun:test";
import { parseReport } from "./reportMarkdown";
import { layoutReport, screenMarkdown, splitChallenge, splitFinding } from "./reportSections";

const inlineOf = (md: string) => {
  const list = parseReport(md).find((n) => n.type === "list");
  if (list?.type !== "list") throw new Error("no list");
  return list.items[0] ?? [];
};

test("reference sections fold away; the rest keep their order", () => {
  const out = layoutReport(parseReport("## Bottom line\n\nYes.\n\n## Coverage matrix\n\nTable.\n\n## Findings by dimension\n\nText.\n"));
  expect(out.reference.map((r) => r.title)).toEqual(["Coverage matrix"]);
  expect(out.main).toHaveLength(4);
});

test("the verdict line goes, but a sentence written after the label stays", () => {
  expect(screenMarkdown("**Enough to answer, with gaps.** The evidence is enough.\n\nBody").trim()).toBe("Body");
  expect(screenMarkdown("**Enough to answer, with gaps.** Demand looks workable. {{certainty:contested}}").trim()).toBe(
    "Demand looks workable. {{certainty:contested}}",
  );
});

test("a finding splits into sentence, citations and note", () => {
  const f = splitFinding(inlineOf("- Prices rose [C1] [C2] (older sources: 2024 [C9]) {{certainty:supported}}\n"));
  expect(f?.cites).toEqual(["C1", "C2"]);
  expect(f?.note.some((n) => n.t === "cite" && n.id === "C9")).toBe(true);
  expect(splitFinding(inlineOf("- No citation here.\n"))).toBeNull();
});

test("a challenge keeps its outcome label as written", () => {
  const c = splitChallenge(inlineOf("- Attack (challenge inconclusive): Theft is high. It would change the conclusion if: Fleets lose money.\n"));
  expect(c).toMatchObject({ outcome: "challenge inconclusive", attack: "Theft is high." });
});
