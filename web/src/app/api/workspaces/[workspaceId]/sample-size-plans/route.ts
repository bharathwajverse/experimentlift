import { NextRequest } from "next/server";
import { planningEnvelope, planningInput } from "@/lib/report-contract";
import { proxyBackend } from "@/lib/backend";
import { badRequest, ids, requestBody } from "@/lib/routes";
export async function POST(request: NextRequest, context: { params: Promise<{ workspaceId: string }> }) {
  try {
    const [workspace] = ids((await context.params).workspaceId);
    return proxyBackend(request, `/v1/workspaces/${workspace}/sample-size-plans`, planningEnvelope,
      () => requestBody(request, planningInput));
  } catch { return badRequest(); }
}
