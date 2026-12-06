import { NextRequest } from "next/server";
import { revisionEnvelope } from "@/lib/contract";
import { proxyBackend } from "@/lib/backend";
import { badRequest, ids } from "@/lib/routes";

type Context = { params: Promise<{ workspaceId: string; experimentId: string; revisionId: string }> };
export async function POST(request: NextRequest, context: Context) {
  try {
    const { workspaceId, experimentId, revisionId } = await context.params;
    const [workspace, experiment, revision] = ids(workspaceId, experimentId, revisionId);
    return proxyBackend(request, `/v1/workspaces/${workspace}/experiments/${experiment}/revisions/${revision}/activate`, revisionEnvelope, {});
  } catch { return badRequest(); }
}
