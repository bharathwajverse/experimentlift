import { describe, expect, it } from "vitest";
import { assertSameOrigin, safeWorkspaceId } from "./security";

describe("same-origin mutations", () => {
  it("accepts the configured origin and rejects missing or foreign origins", () => {
    expect(() => assertSameOrigin("https://app.example", "https://app.example")).not.toThrow();
    expect(() => assertSameOrigin(null, "https://app.example")).toThrow();
    expect(() => assertSameOrigin("https://evil.example", "https://app.example")).toThrow();
  });
  it("requires a UUID workspace id", () => {
    expect(safeWorkspaceId("22222222-2222-4222-8222-222222222222")).toBeTruthy();
    expect(() => safeWorkspaceId("../../etc")).toThrow();
  });
});
