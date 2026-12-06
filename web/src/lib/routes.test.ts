import { describe, expect, it } from "vitest";
import { NextRequest } from "next/server";
import { createExperiment, requestBody } from "./routes";

describe("bounded mutation input", () => {
  it("rejects an oversized JSON body when Content-Length is absent", async () => {
    const request = new NextRequest("http://localhost/api/workspaces/x/experiments", {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ experiment_key: "x".repeat(9000) }),
    });
    expect(request.headers.get("content-length")).toBeNull();
    await expect(requestBody(request, createExperiment)).rejects.toThrow("Request too large");
  });
});
