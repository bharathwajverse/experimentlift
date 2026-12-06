import { z } from "zod";
import { errorEnvelope } from "./contract";

export class ClientError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

export async function api<T>(path: string, schema: z.ZodType<T>, options?: { method: "POST"; body: unknown }): Promise<T> {
  const response = await fetch(path, { method: options?.method ?? "GET",
    headers: options ? { "content-type": "application/json" } : undefined,
    body: options ? JSON.stringify(options.body) : undefined,
    cache: "no-store", credentials: "same-origin" });
  const json: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const parsed = errorEnvelope.safeParse(json);
    throw new ClientError(response.status, parsed.success ? parsed.data.error.message : "The workspace is unavailable.");
  }
  return schema.parse(json);
}
