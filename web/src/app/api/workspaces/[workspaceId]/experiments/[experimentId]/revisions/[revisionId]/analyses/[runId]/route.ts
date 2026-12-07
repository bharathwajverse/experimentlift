import { NextRequest } from "next/server";
import { analysisEnvelope } from "@/lib/report-contract";
import { proxyBackend } from "@/lib/backend";
import { badRequest, ids } from "@/lib/routes";
type Context = { params: Promise<{ workspaceId: string; experimentId: string; revisionId: string; runId: string }> };
export async function GET(request: NextRequest, context: Context) {
  try {
    const { workspaceId, experimentId, revisionId, runId } = await context.params;
    const [workspace, experiment, revision, run] = ids(workspaceId, experimentId, revisionId, runId);
    return proxyBackend(request, `/v1/workspaces/${workspace}/experiments/${experiment}/revisions/${revision}/analyses/${run}`, analysisEnvelope);
  } catch { return badRequest(); }
}
