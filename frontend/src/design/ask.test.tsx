import { describe, expect, test } from "bun:test";
import type { ResearchAnswer } from "@contracts/types";
import { renderToStaticMarkup } from "react-dom/server";
import { AnswerCard, HitList } from "../components/ask/AskPanel";
import { askBlocked, excerpt, markTerms } from "../lib/ask";

const base: ResearchAnswer = {
  id: "Q1",
  run_id: "R1",
  question: "How long did it last?",
  asked_at: "2026-12-24T00:00:00Z",
  covered: "yes",
};

describe("asking finished research", () => {
  test("an answer from several reviews links to the one it comes from, and an unread paper can be read", () => {
    const html = renderToStaticMarkup(
      <AnswerCard
        answer={{
          ...base,
          across: 2,
          covered: "partly",
          points: [{ text: "T", quote: "q", passage_id: "P1", source_id: "S1", label: "L", url: "", run_id: "R7" }],
          unread: [{ paper_id: "W1", label: "Bo 2020", title: "Late", url: "", run_id: "R8" }],
        }}
        onRead={() => {}}
      />,
    );
    for (const s of ["#/run/R7", "#/run/R8", "Read this paper"]) expect(html).toContain(s);
  });

  test("an answer shows its quote and its paper", () => {
    const html = renderToStaticMarkup(
      <AnswerCard
        answer={{
          ...base,
          short: "About a year.",
          points: [{ text: "It lasted a year.", quote: "lasted for one year", passage_id: "P1", source_id: "S1", label: "Lo et al. 2018", url: "https://a.example/x", secondhand: true }],
        }}
        onResearch={() => {}}
      />,
    );
    for (const s of ["About a year.", "lasted for one year", "Lo et al. 2018", "https://a.example/x", "Answered from this research", "repeating earlier research"]) expect(html).toContain(s);
    expect(html).not.toContain("Research this question");
  });

  test("not covered says so and offers new research, never a link that is not a web page", () => {
    const html = renderToStaticMarkup(
      <AnswerCard
        answer={{ ...base, covered: "no", removed: 2, unread: [{ paper_id: "W1", label: "Bo 2020", title: "Late starts", url: "javascript:alert(1)" }] }}
        onResearch={() => {}}
      />,
    );
    for (const s of ["Not covered", "Nothing this research read", "Late starts", "Research this question", "2 points were left out"]) expect(html).toContain(s);
    expect(html).not.toContain("javascript:");
  });

  test("a demo or a running run cannot be asked", () => {
    expect(askBlocked("REPLAY", "completed")).toContain("recorded demo");
    expect(askBlocked("LIVE", "running")).toContain("finished");
    expect(askBlocked("LIVE", "completed")).toBeNull();
    expect(askBlocked("LIVE", "failed")).toBeNull();
  });
});

describe("search", () => {
  test("marks word beginnings only, and odd characters are plain text", () => {
    expect(markTerms("Sleeping pupils asleep", ["sleep"]).filter((s) => s.mark).map((s) => s.text)).toEqual(["Sleeping"]);
    expect(markTerms("a (b", ["(b", "["]).map((s) => s.text).join("")).toBe("a (b");
    expect(markTerms("plain", [])).toEqual([{ text: "plain", mark: false }]);
  });

  test("a long passage is cut around the first match", () => {
    const text = `${"lead ".repeat(100)}actigraphy ${"tail ".repeat(100)}`;
    const cut = excerpt(text, ["actigraph"]);
    expect(cut).toContain("actigraphy");
    expect(cut.length).toBeLessThan(300);
    expect(excerpt("short", ["x"])).toBe("short");
  });

  test("groups results and says when nothing is found", () => {
    const html = renderToStaticMarkup(
      <HitList
        results={{ query: "sleep", terms: ["sleep"], total: 9, hits: [{ kind: "statement", text: "Sleep rose.", label: "A 2020", claim_id: "C1" }, { kind: "paper", text: "Sleep later", label: "B 2021", url: "https://b.example" }] }}
        onOpenClaim={() => {}}
      />,
    );
    for (const s of ["Best 2 of 9", "Checked statements", "Found but not read"]) expect(html).toContain(s);
    expect(renderToStaticMarkup(<HitList results={{ query: "zebra" }} onOpenClaim={() => {}} />)).toContain("Nothing found");
  });
});
