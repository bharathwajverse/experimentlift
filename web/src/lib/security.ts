import { z } from "zod";

export function safeWorkspaceId(value: string): string {
  return z.uuid().parse(value);
}

export function assertSameOrigin(origin: string | null, appOrigin: string): void {
  if (!origin || new URL(origin).origin !== new URL(appOrigin).origin) {
    throw new Error("Origin does not match this application");
  }
}
