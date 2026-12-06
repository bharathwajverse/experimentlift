import { afterEach, expect, it, vi } from "vitest";

const capture = vi.hoisted(() => vi.fn());
vi.mock("next-auth", () => ({ default: capture }));
afterEach(() => { vi.unstubAllEnvs(); vi.resetModules(); });

it("keeps provider credentials and backend tokens out of the public session", async () => {
  vi.stubEnv("EXPERIMENTLIFT_OIDC_ISSUER", "https://identity.example");
  vi.stubEnv("EXPERIMENTLIFT_OIDC_CLIENT_ID", "client");
  vi.stubEnv("EXPERIMENTLIFT_OIDC_CLIENT_SECRET", "private-client-secret");
  vi.stubEnv("AUTH_SECRET", "x".repeat(48));
  capture.mockReturnValue({ handlers: {}, auth: vi.fn(), signIn: vi.fn(), signOut: vi.fn() });
  await import("../auth");
  const config = capture.mock.calls.at(-1)![0];
  expect(config.providers[0].checks).toEqual(["pkce", "state"]);
  const token = await config.callbacks.jwt({ token: { sub: "user" }, account: {
    access_token: "private-access-token", expires_at: 123 } });
  expect(token.backendAccessToken).toBe("private-access-token");
  expect(await config.callbacks.jwt({ token })).toEqual(token);
  const session = await config.callbacks.session({ session: { user: { name: "Reader", email: "reader@example.test" },
    expires: "later", backendAccessToken: token.backendAccessToken } });
  expect(session).toEqual({ user: { name: "Reader", email: "reader@example.test", image: null }, expires: "later" });
  expect(JSON.stringify(session)).not.toContain("private");
  expect((await config.callbacks.session({ session: { expires: "later" } })).user.name).toBeNull();
});

it("does not configure a login provider without complete credentials", async () => {
  vi.stubEnv("EXPERIMENTLIFT_OIDC_ISSUER", "");
  capture.mockReturnValue({ handlers: {}, auth: vi.fn(), signIn: vi.fn(), signOut: vi.fn() });
  await import("../auth");
  expect(capture.mock.calls.at(-1)![0].providers).toEqual([]);
});
