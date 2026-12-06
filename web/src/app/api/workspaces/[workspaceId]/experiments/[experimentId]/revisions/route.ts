import { NextRequest } from "next/server";
import { revisionEnvelope, revisionPage } from "@/lib/contract";
import { proxyBackend } from "@/lib/backend";
import { badRequest, createRevision, ids, pageQuery, requestBody } from "@/lib/routes";

type Context = { params: Promise<{ workspaceId: string; experimentId: string }> };
export async function GET(request: NextRequest, context: Context) {
  try {
    const { workspaceId, experimentId } = await context.params;
    const [workspace, experiment] = ids(workspaceId, experimentId);
    return proxyBackend(request, `/v1/workspaces/${workspace}/experiments/${experiment}/revisions?${pageQuery(request, "number")}`, revisionPage);
  } catch { return badRequest(); }
}
export async function POST(request: NextRequest, context: Context) {
  try {
    const { workspaceId, experimentId } = await context.params;
    const [workspace, experiment] = ids(workspaceId, experimentId);
    return proxyBackend(request, `/v1/workspaces/${workspace}/experiments/${experiment}/revisions`, revisionEnvelope,
      () => requestBody(request, createRevision));
  } catch { return badRequest(); }
}
