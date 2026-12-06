import { NextRequest, NextResponse } from "next/server";
import { z } from "zod";
import { safeWorkspaceId } from "./security";

export const badRequest = () => NextResponse.json({ success: false, data: null,
  error: { code: "validation_error", message: "Invalid request" } }, { status: 422 });

export function ids(...values: string[]): string[] {
  return values.map(safeWorkspaceId);
}

export function pageQuery(request: NextRequest, kind: "uuid" | "number"): string {
  const params = new URL(request.url).searchParams;
  const limit = z.coerce.number().int().min(1).max(100).parse(params.get("limit") ?? "20");
  const cursor = params.get("cursor");
  const next = new URLSearchParams({ limit: String(limit) });
  if (cursor !== null) {
    next.set("cursor", kind === "uuid" ? z.uuid().parse(cursor) :
      String(z.coerce.number().int().positive().parse(cursor)));
  }
  return next.toString();
}

export const createExperiment = z.strictObject({ experiment_key: z.string().trim().min(1).max(128) });
export const createRevision = z.strictObject({
  allocation: z.strictObject({ control: z.number().positive().lt(1), treatment: z.number().positive().lt(1) }),
  practical_threshold: z.number().nonnegative().finite(),
  started_at: z.iso.datetime({ offset: true }),
  ends_at: z.iso.datetime({ offset: true }),
}).refine((value) => Math.abs(value.allocation.control + value.allocation.treatment - 1) < 1e-10 &&
  Date.parse(value.ends_at) > Date.parse(value.started_at));

export async function requestBody(request: NextRequest, schema: z.ZodType): Promise<unknown> {
  if (request.headers.get("content-type")?.split(";")[0] !== "application/json") throw new Error("JSON required");
  const length = request.headers.get("content-length");
  if (length !== null && (!/^\d+$/.test(length) || Number(length) > 8192)) throw new Error("Request too large");
  if (!request.body) throw new Error("JSON required");
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 8192) throw new Error("Request too large");
      chunks.push(value);
    }
  } finally { await reader.cancel().catch(() => undefined); }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  return schema.parse(JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes)));
}
