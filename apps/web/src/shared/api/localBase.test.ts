import { describe, expect, it } from "vitest";
import { canonicalLocalBase, isAllowedLocalBase } from "./http";

describe("canonicalLocalBase", () => {
  it("rebuilds allowed local runner bases", () => {
    expect(canonicalLocalBase("http://127.0.0.1:8765/")).toBe("http://127.0.0.1:8765");
    expect(canonicalLocalBase(" http://LOCALHOST:3000 ")).toBe("http://localhost:3000");
    expect(canonicalLocalBase("http://127.0.0.1")).toBe("http://127.0.0.1");
  });

  it("rejects anything that is not a bare local http origin", () => {
    for (const bad of [
      "https://127.0.0.1:8765",
      "http://evil.example.com",
      "http://127.0.0.1.evil.example.com",
      "http://user:pw@127.0.0.1:8765",
      "http://127.0.0.1:8765/api",
      "http://127.0.0.1:8765?x=1",
      "javascript:alert(1)",
      "not a url",
    ]) {
      expect(canonicalLocalBase(bad)).toBe("");
      expect(isAllowedLocalBase(bad)).toBe(false);
    }
    expect(isAllowedLocalBase("")).toBe(true);
  });
});
