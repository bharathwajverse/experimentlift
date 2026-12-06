import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { encode } from "@auth/core/jwt";
import { NextRequest } from "next/server";
import { experimentPage } from "./contract";
import { proxyBackend } from "./backend";

const experiment = { id: "11111111-1111-4111-8111-111111111111", workspace_id: "22222222-2222-4222-8222-222222222222", experiment_key: "synthetic", created_at: "2026-12-06T00:00:00Z" };
const backendPage = { success: true, data: [experiment], error: null, pagination: { next_cursor: null } };

async function request(method = "GET", origin?: string, expiresAt = Math.floor(Date.now() / 1000) + 300) {
  const session = await encode({ token: { backendAccessToken: "private-access-token", backendExpiresAt: expiresAt }, secret: process.env.AUTH_SECRET!, salt: "authjs.session-token" });
  return new NextRequest("http://localhost:3000/api/workspaces/22222222-2222-4222-8222-222222222222/experiments", {
    method, headers: { cookie: `authjs.session-token=${session}`, ...(origin ? { origin } : {}) },
  });
}

describe("server-only backend proxy", () => {
  beforeEach(() => {
    process.env.AUTH_SECRET = "local-test-secret-with-enough-entropy-123456";
    process.env.EXPERIMENTLIFT_APP_ORIGIN = "http://localhost:3000";
    process.env.EXPERIMENTLIFT_API_URL = "http://127.0.0.1:8000";
  });
  afterEach(() => { vi.unstubAllGlobals(); });

  it("forwards a valid access token server-side without exposing it in JSON", async () => {
    const fetcher = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response(JSON.stringify(backendPage), { status: 200 }));
    vi.stubGlobal("fetch", fetcher);
    const response = await proxyBackend(await request(), "/v1/workspaces/22222222-2222-4222-8222-222222222222/experiments", experimentPage);
    expect(response.status).toBe(200);
    expect((fetcher.mock.calls[0][1]?.headers as Record<string, string>).authorization).toBe("Bearer private-access-token");
    expect(await response.text()).not.toContain("private-access-token");
  });
  it("rejects cross-origin mutations before calling the backend", async () => {
    const fetcher = vi.fn(); vi.stubGlobal("fetch", fetcher);
    const response = await proxyBackend(await request("POST", "https://evil.example"), "/v1/workspaces/x/experiments", experimentPage, {});
    expect(response.status).toBe(403);
    expect(fetcher).not.toHaveBeenCalled();
  });
  it("rejects expired backend tokens", async () => {
    const fetcher = vi.fn(); vi.stubGlobal("fetch", fetcher);
    const response = await proxyBackend(await request("GET", undefined, 1), "/v1/workspaces/x/experiments", experimentPage);
    expect(response.status).toBe(401);
    expect(fetcher).not.toHaveBeenCalled();
  });
  it("fails closed when the session secret is weak", async () => {
    const signedRequest = await request();
    process.env.AUTH_SECRET = "short";
    const fetcher = vi.fn(); vi.stubGlobal("fetch", fetcher);
    const response = await proxyBackend(signedRequest, "/v1/workspaces/x/experiments", experimentPage);
    expect(response.status).toBe(503);
    expect(fetcher).not.toHaveBeenCalled();
  });
  it("preserves a backend authorization denial without exposing headers", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ success: false, data: null,
      error: { code: "forbidden", message: "Owner required" } }), { status: 403 })));
    const response = await proxyBackend(await request(), "/v1/workspaces/x/experiments", experimentPage);
    expect(response.status).toBe(403);
    expect((await response.json()).error.code).toBe("forbidden");
  });
  it("reads mutation input only after the session and origin pass", async () => {
    const readBody = vi.fn(async () => ({ experiment_key: "synthetic" }));
    const fetcher = vi.fn(async () => new Response(JSON.stringify(backendPage), { status: 200 }));
    vi.stubGlobal("fetch", fetcher);
    const denied = await proxyBackend(await request("POST", "https://evil.example"), "/v1/workspaces/x/experiments", experimentPage, readBody);
    expect(denied.status).toBe(403);
    expect(readBody).not.toHaveBeenCalled();
    await proxyBackend(await request("POST", "http://localhost:3000"), "/v1/workspaces/x/experiments", experimentPage, readBody);
    expect(readBody).toHaveBeenCalledOnce();
  });
});
