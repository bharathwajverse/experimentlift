import { NextRequest } from "next/server";
import { experimentEnvelope } from "@/lib/contract";
import { proxyBackend } from "@/lib/backend";
import { badRequest, ids } from "@/lib/routes";

type Context = { params: Promise<{ workspaceId: string; experimentId: string }> };
export async function GET(request: NextRequest, context: Context) {
  try {
    const { workspaceId, experimentId } = await context.params;
    const [workspace, experiment] = ids(workspaceId, experimentId);
    return proxyBackend(request, `/v1/workspaces/${workspace}/experiments/${experiment}`, experimentEnvelope);
  } catch { return badRequest(); }
}
