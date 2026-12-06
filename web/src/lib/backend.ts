import { getToken } from "next-auth/jwt";
import { NextRequest, NextResponse } from "next/server";
import { z } from "zod";
import { errorEnvelope } from "./contract";
import { assertSameOrigin } from "./security";

export function backendBaseUrl(): string {
  const value = process.env.EXPERIMENTLIFT_API_URL;
  if (!value) throw new Error("Backend URL is not configured");
  const url = new URL(value);
  if (url.protocol !== "https:" && !(url.protocol === "http:" && ["localhost", "127.0.0.1"].includes(url.hostname))) {
    throw new Error("Backend URL must use HTTPS or loopback HTTP");
  }
  if (url.username || url.password || url.search || url.hash) throw new Error("Invalid backend URL");
  return url.origin;
}

export function parseBackendResponse(value: unknown, schema: z.ZodType): unknown {
  if (errorEnvelope.safeParse(value).success) return value;
  return schema.parse(value);
}

export async function proxyBackend(request: NextRequest, path: string, schema: z.ZodType,
                                   body?: unknown | (() => Promise<unknown>)): Promise<NextResponse> {
  const method = body === undefined ? "GET" : "POST";
  if (method === "POST") {
    try { assertSameOrigin(request.headers.get("origin"), process.env.EXPERIMENTLIFT_APP_ORIGIN ?? ""); }
    catch { return NextResponse.json({ success: false, data: null,
      error: { code: "forbidden", message: "Invalid request origin" } }, { status: 403 }); }
  }
  const secret = process.env.AUTH_SECRET;
  if (!secret || new TextEncoder().encode(secret).byteLength < 32) return NextResponse.json({ success: false, data: null,
    error: { code: "unavailable", message: "Identity is not configured" } }, { status: 503 });
  const secureCookie = new URL(process.env.EXPERIMENTLIFT_APP_ORIGIN ?? "http://localhost").protocol === "https:";
  const session = await getToken({ req: request, secret, secureCookie });
  if (typeof session?.backendAccessToken !== "string" ||
      typeof session.backendExpiresAt !== "number" ||
      session.backendExpiresAt * 1000 <= Date.now()) {
    return NextResponse.json({ success: false, data: null,
      error: { code: "unauthorized", message: "Sign in again" } }, { status: 401 });
  }
  let parsedBody: unknown = body;
  if (typeof body === "function") {
    try { parsedBody = await body(); }
    catch { return NextResponse.json({ success: false, data: null,
      error: { code: "validation_error", message: "Invalid request" } }, { status: 422 }); }
  }
  try {
    const response = await fetch(new URL(path, backendBaseUrl()), {
      method,
      headers: { authorization: `Bearer ${session.backendAccessToken}`,
                 ...(body === undefined ? {} : { "content-type": "application/json" }) },
      body: body === undefined ? undefined : JSON.stringify(parsedBody),
      cache: "no-store",
      signal: AbortSignal.timeout(10000),
    });
    const value = await response.json();
    const parsed = parseBackendResponse(value, schema);
    return NextResponse.json(parsed, { status: response.status,
      headers: { "cache-control": "no-store" } });
  } catch {
    return NextResponse.json({ success: false, data: null,
      error: { code: "unavailable", message: "Workspace service is unavailable" } }, { status: 502 });
  }
}
