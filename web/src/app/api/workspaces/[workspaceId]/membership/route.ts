import { NextRequest } from "next/server";
import { membershipEnvelope } from "@/lib/contract";
import { proxyBackend } from "@/lib/backend";
import { badRequest, ids } from "@/lib/routes";

type Context = { params: Promise<{ workspaceId: string }> };
export async function GET(request: NextRequest, context: Context) {
  try {
    const [workspace] = ids((await context.params).workspaceId);
    return proxyBackend(request, `/v1/workspaces/${workspace}/membership`, membershipEnvelope);
  } catch { return badRequest(); }
}
