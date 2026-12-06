import { beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest, NextResponse } from "next/server";
import * as experiments from "../app/api/workspaces/[workspaceId]/experiments/route";
import * as revisions from "../app/api/workspaces/[workspaceId]/experiments/[experimentId]/revisions/route";
import * as detail from "../app/api/workspaces/[workspaceId]/experiments/[experimentId]/route";
import * as membership from "../app/api/workspaces/[workspaceId]/membership/route";
import * as activation from "../app/api/workspaces/[workspaceId]/experiments/[experimentId]/revisions/[revisionId]/activate/route";
import * as close from "../app/api/workspaces/[workspaceId]/experiments/[experimentId]/revisions/[revisionId]/close/route";
import * as analyses from "../app/api/workspaces/[workspaceId]/experiments/[experimentId]/revisions/[revisionId]/analyses/route";
import * as analysis from "../app/api/workspaces/[workspaceId]/experiments/[experimentId]/revisions/[revisionId]/analyses/[runId]/route";
import * as planning from "../app/api/workspaces/[workspaceId]/sample-size-plans/route";
import { proxyBackend } from "./backend";

vi.mock("./backend", () => ({ proxyBackend: vi.fn() }));
const id = "22222222-2222-4222-8222-222222222222";
const context = (workspaceId = id) => ({ params: Promise.resolve({ workspaceId, experimentId: id, revisionId: id, runId: id }) });
const request = (query = "") => new NextRequest(`http://localhost/api/test${query}`);
beforeEach(() => {
  vi.mocked(proxyBackend).mockReset();
  vi.mocked(proxyBackend).mockImplementation(async (_request, _path, _schema, body) => {
    try { return NextResponse.json({ body: typeof body === "function" ? await body() : null }); }
    catch { return NextResponse.json({}, { status: 422 }); }
  });
});
describe("scoped route handlers", () => {
  it("validates identifiers before forwarding any read", async () => {
    for (const route of [experiments, revisions, detail, membership]) {
      expect((await route.GET(request(), context("../foreign"))).status).toBe(422);
    }
    expect(proxyBackend).not.toHaveBeenCalled();
  });
  it("preserves bounded cursors in list requests", async () => {
    await experiments.GET(request(`?limit=2&cursor=${id}`), context());
    expect(vi.mocked(proxyBackend).mock.calls[0][1]).toBe(`/v1/workspaces/${id}/experiments?limit=2&cursor=${id}`);
    await revisions.GET(request("?limit=3&cursor=20"), context());
    expect(vi.mocked(proxyBackend).mock.calls[1][1]).toContain("revisions?limit=3&cursor=20");
    expect((await experiments.GET(request("?limit=101"), context())).status).toBe(422);
    expect((await revisions.GET(request("?cursor=-1"), context())).status).toBe(422);
  });
  it("scopes single-record and membership reads", async () => {
    await detail.GET(request(), context());
    await membership.GET(request(), context());
    expect(vi.mocked(proxyBackend).mock.calls.map((call) => call[1])).toEqual([
      `/v1/workspaces/${id}/experiments/${id}`, `/v1/workspaces/${id}/membership`]);
  });
  it("validates create and revision JSON before forwarding a write", async () => {
    const post = (body: unknown) => new NextRequest("http://localhost/api/test", { method: "POST",
      headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    expect(await (await experiments.POST(post({ experiment_key: " study " }), context())).json()).toEqual({ body: { experiment_key: "study" } });
    expect((await experiments.POST(post({ experiment_key: "" }), context())).status).toBe(422);
    const revision = { allocation: { control: .5, treatment: .5 }, practical_threshold: .01,
      started_at: "2026-12-06T00:00:00Z", ends_at: "2026-12-20T00:00:00Z" };
    expect((await revisions.POST(post(revision), context())).status).toBe(200);
    expect((await revisions.POST(post({ ...revision, ends_at: revision.started_at }), context())).status).toBe(422);
    expect((await activation.POST(post({}), context())).status).toBe(200);
    expect((await activation.POST(post({}), context("bad"))).status).toBe(422);
  });
  it("validates and scopes planning and report history routes", async () => {
    const post = (body: unknown) => new NextRequest("http://localhost/api/test", { method: "POST",
      headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    expect((await planning.POST(post({ baseline_conversion: .1, treatment_conversion: .13, power: .8, alpha: .05 }), context())).status).toBe(200);
    expect((await planning.POST(post({ baseline_conversion: "bad" }), context())).status).toBe(422);
    await analyses.GET(request("?limit=2&cursor=5"), context());
    expect(vi.mocked(proxyBackend).mock.calls.at(-1)![1]).toBe(`/v1/workspaces/${id}/experiments/${id}/revisions/${id}/analyses?limit=2&cursor=5`);
    expect((await analyses.GET(request("?limit=0"), context())).status).toBe(422);
    expect((await analyses.POST(post({ data_source: "SYNTHETIC" }), context())).status).toBe(200);
    expect((await analyses.POST(post({ data_source: "REAL" }), context())).status).toBe(422);
    await analysis.GET(request(), context());
    expect(vi.mocked(proxyBackend).mock.calls.at(-1)![1]).toContain(`/analyses/${id}`);
    expect((await close.POST(post({}), context())).status).toBe(200);
    expect((await close.POST(post({}), context("bad"))).status).toBe(422);
    expect((await analysis.GET(request(), context("bad"))).status).toBe(422);
    expect((await planning.POST(post({}), context("bad"))).status).toBe(422);
  });
});
