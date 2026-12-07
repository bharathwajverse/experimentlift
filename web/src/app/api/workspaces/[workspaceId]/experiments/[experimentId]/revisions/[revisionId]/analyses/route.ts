import { NextRequest } from "next/server";
import { z } from "zod";
import { analysisEnvelope, analysisPage } from "@/lib/report-contract";
import { proxyBackend } from "@/lib/backend";
import { badRequest, ids, pageQuery, requestBody } from "@/lib/routes";
type Context = { params: Promise<{ workspaceId: string; experimentId: string; revisionId: string }> };
async function path(context: Context) {
  const { workspaceId, experimentId, revisionId } = await context.params;
  const [workspace, experiment, revision] = ids(workspaceId, experimentId, revisionId);
  return `/v1/workspaces/${workspace}/experiments/${experiment}/revisions/${revision}/analyses`;
}
export async function GET(request: NextRequest, context: Context) {
  try { return proxyBackend(request, `${await path(context)}?${pageQuery(request, "number")}`, analysisPage); }
  catch { return badRequest(); }
}
export async function POST(request: NextRequest, context: Context) {
  try { return proxyBackend(request, await path(context), analysisEnvelope,
    () => requestBody(request, z.strictObject({ data_source: z.enum(["SYNTHETIC", "OBSERVED"]) }))); }
  catch { return badRequest(); }
}
