import { expect, test } from "bun:test";
import { ageBucket, coverageReasonText, figureText, plainPlurals, rollupText, domainOf, formatRunCost, formatSeconds, formatUsd, stateStyle } from "./format";

const now = new Date("2026-06-01T00:00:00Z");

test("ageBucket buckets", () => {
  expect(ageBucket("2026-01-01", now)).toBe("under 12 months");
  expect(ageBucket("2024-06-01", now)).toBe("12 to 36 months");
  expect(ageBucket("2019-01-01", now)).toBe("over 36 months");
  expect(ageBucket(null, now)).toBe("date unknown");
  expect(ageBucket("garbage", now)).toBe("date unknown");
});

test("domainOf, formatters, stateStyle", () => {
  expect(domainOf("https://a.example.invalid/x")).toBe("a.example.invalid");
  expect(domainOf("not a url")).toBe("not a url");
  expect(formatSeconds(75)).toBe("1m 15s");
  expect(formatUsd(0.5)).toBe("$0.500");
  expect(stateStyle("RED").icon).toBe("XOctagon");
  expect(stateStyle("GREEN").label).toBe("Well supported");
});

test("safeHref allows only http(s)", async () => {
  const { safeHref } = await import("./format");
  expect(safeHref("https://a.example.invalid/x")).toBe("https://a.example.invalid/x");
  expect(safeHref("javascript:alert(1)")).toBeUndefined();
  expect(safeHref("data:text/html,x")).toBeUndefined();
  expect(safeHref("nonsense")).toBeUndefined();
});

test("formatRunCost never shows a misleading zero when cost is unknown", () => {
  expect(formatRunCost({ cost_usd: 0, cost_known: false })).toBe("Cost unavailable");
  expect(formatRunCost({})).toBe("Cost unavailable");
  expect(formatRunCost({ cost_usd: 0.0431, cost_known: true })).toBe("≈$0.043");
});

test("coverageReasonText rewords the short-of-origins reason and leaves others alone", () => {
  expect(coverageReasonText("2 sources, 2 origins: 1 of the 2 independent origins required.")).toBe(
    "2 sources, 2 origins, but only 1 fully supports this point; 2 independent sources are needed.",
  );
  expect(
    coverageReasonText(
      "3 sources, 3 origins: 2 of the 3 independent origins required. Independence between these origins is unestablished.",
    ),
  ).toBe(
    "3 sources, 3 origins, but only 2 fully support this point; 3 independent sources are needed. Independence between these origins is unestablished.",
  );
  const other = "1 source, 1 origin: the evidence only partially supports this slot.";
  expect(coverageReasonText(other)).toBe(other);
});

test("figureText drops a unit the name repeats and a one-time period", () => {
  expect(figureText({ attribute: "battery_cost_inr", value_num: 30000, unit: "INR", period: "one_time" })).toBe("Battery cost: 30,000 INR");
  expect(figureText({ attribute: "monthly_price", value_num: 1499, unit: "INR", period: "month" })).toBe("Monthly price: 1,499 INR per month");
  expect(figureText({ attribute: "x", value_num: null })).toBeNull();
});

test("plainPlurals writes counts as a person would", () => {
  expect(plainPlurals("1 challenge(s) weakened the conclusion.")).toBe("1 challenge weakened the conclusion.");
  expect(plainPlurals("5 of 6 challenge(s) could not be settled")).toBe("5 of 6 challenges could not be settled");
  expect(plainPlurals("4 other pair(s) of figures; 1 other pair(s)")).toBe("4 other pairs of figures; 1 other pair");
  expect(plainPlurals("Critical slot(s) with limited evidence: a")).toBe("Critical slots with limited evidence: a");
});

test("rollupText is silent when a topic holds up", () => {
  expect(rollupText("GREEN", "Worst critical slot: A is GREEN.")).toBeNull();
  expect(rollupText("RED", "Worst critical slot: A is RED.")).toBe("Weakest key point: A is not enough evidence.");
});
