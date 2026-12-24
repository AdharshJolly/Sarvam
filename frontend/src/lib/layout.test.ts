import { describe, expect, test } from "bun:test";
import { countNumber } from "./layout";

describe("countNumber", () => {
  test("reads the leading number of a count label", () => {
    expect(countNumber("3")).toBe(3);
    expect(countNumber("2 open")).toBe(2);
    expect(countNumber("0 open")).toBe(0);
  });

  test("returns null when there is no number", () => {
    expect(countNumber(undefined)).toBeNull();
    expect(countNumber("")).toBeNull();
    expect(countNumber("none")).toBeNull();
  });
});
