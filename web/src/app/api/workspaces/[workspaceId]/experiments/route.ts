import { NextRequest } from "next/server";
import { experimentEnvelope, experimentPage } from "@/lib/contract";
import { proxyBackend } from "@/lib/backend";
import { badRequest, createExperiment, ids, pageQuery, requestBody } from "@/lib/routes";

type Context = { params: Promise<{ workspaceId: string }> };

export async function GET(request: NextRequest, context: Context) {
  try {
    const [workspace] = ids((await context.params).workspaceId);
    return proxyBackend(request, `/v1/workspaces/${workspace}/experiments?${pageQuery(request, "uuid")}`, experimentPage);
  } catch { return badRequest(); }
}

export async function POST(request: NextRequest, context: Context) {
  try {
    const [workspace] = ids((await context.params).workspaceId);
    return proxyBackend(request, `/v1/workspaces/${workspace}/experiments`, experimentEnvelope,
      () => requestBody(request, createExperiment));
  } catch { return badRequest(); }
}
