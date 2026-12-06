import { describe, expect, it } from "vitest";
import { parseExperimentPage, parseRevisionPage } from "./contract";

const experiment = { id: "11111111-1111-4111-8111-111111111111", workspace_id: "22222222-2222-4222-8222-222222222222", experiment_key: "launch-a", created_at: "2026-12-06T00:00:00Z" };

describe("backend envelopes", () => {
  it("accepts a bounded experiment page with a cursor", () => {
    expect(parseExperimentPage({ success: true, data: [experiment], error: null, pagination: { next_cursor: experiment.id } }).data[0].experiment_key).toBe("launch-a");
  });
  it("rejects malformed or contradictory backend data", () => {
    expect(() => parseExperimentPage({ success: true, data: [{ ...experiment, id: "bad" }], error: null, pagination: { next_cursor: null } })).toThrow();
    expect(() => parseRevisionPage({ success: true, data: [], error: { code: "bad", message: "bad" }, pagination: { next_cursor: null } })).toThrow();
  });
});
