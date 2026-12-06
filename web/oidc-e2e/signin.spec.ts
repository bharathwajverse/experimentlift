import { test, expect } from "@playwright/test";
import { createHash, randomBytes } from "node:crypto";

const workspace = "22222222-2222-4222-8222-222222222222";

test("real code and PKCE sign-in opens a workspace without publishing backend tokens", async ({ page, context, request }) => {
  // No cookie minting: start with an empty browser and use Auth.js and issuer UI.
  expect((await context.cookies()).length).toBe(0);
  await page.goto("/");
  await page.getByRole("link", { name: "Sign in", exact: true }).click();
  await expect(page.locator('form[action$="/signin/experimentlift"]'))
    .toHaveAttribute("action", "http://localhost:3000/api/auth/signin/experimentlift");
  await page.getByRole("button", { name: /Workspace identity/ }).click();
  await expect(page).toHaveURL(/^https:\/\/127\.0\.0\.1:8443\/authorize/);
  const authorization = new URL(page.url());
  expect(authorization.searchParams.get("code_challenge_method")).toBe("S256");
  expect(authorization.searchParams.get("code_challenge")).toHaveLength(43);
  expect(authorization.searchParams.get("state")).toBeTruthy();
  await page.getByRole("button", { name: "Continue as synthetic owner" }).click();
  await expect(page.getByRole("textbox", { name: "Workspace ID" })).toBeVisible();
  await page.getByRole("textbox", { name: "Workspace ID" }).fill(workspace);
  await page.getByRole("button", { name: /Open workspace/ }).click();
  await expect(page.getByRole("link", { name: "seeded-study" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Experiment key" })).toBeVisible();
  const session = await page.request.get("/api/auth/session");
  expect(session.status()).toBe(200);
  const publicSession = await session.json();
  expect(publicSession.user.email).toBe("synthetic@example.invalid");
  expect(Object.keys(publicSession).sort()).toEqual(["expires", "user"]);
  expect(JSON.stringify(publicSession)).not.toMatch(/access_token|backendAccessToken|id_token|eyJ/);
  const cookies = await context.cookies();
  expect(cookies.find((cookie) => cookie.name === "authjs.session-token")?.httpOnly).toBe(true);
  // The actual API verifier must reject the old synthetic shorthand and malformed JWTs.
  for (const token of ["owner", "not.a.valid-jwt"]) {
    const denied = await request.get(`http://127.0.0.1:8000/v1/workspaces/${workspace}/experiments`,
      { headers: { authorization: `Bearer ${token}` } });
    expect(denied.status()).toBe(401);
  }
  // Exchange a second disposable code directly to exercise the API audience
  // boundary with a correctly signed ID token, not just malformed input.
  const verifier = randomBytes(32).toString("base64url");
  const authorize = await request.get("https://127.0.0.1:8443/authorize", { params: {
    client_id: "disposable-ci-client", redirect_uri: "http://localhost:3000/api/auth/callback/experimentlift",
    response_type: "code", code_challenge_method: "S256",
    code_challenge: createHash("sha256").update(verifier).digest("base64url"),
    scope: "openid", state: "api-audience-check",
  } });
  const ticket = (await authorize.text()).match(/name="ticket" value="([^"]+)"/)?.[1];
  expect(ticket).toBeTruthy();
  const approved = await request.post("https://127.0.0.1:8443/approve", {
    form: { ticket: ticket! }, maxRedirects: 0,
  });
  const code = new URL(approved.headers().location).searchParams.get("code");
  const exchanged = await request.post("https://127.0.0.1:8443/token", {
    headers: { authorization: `Basic ${Buffer.from("disposable-ci-client:disposable-ci-only").toString("base64")}` },
    form: { grant_type: "authorization_code", code: code!, code_verifier: verifier,
      redirect_uri: "http://localhost:3000/api/auth/callback/experimentlift" },
  });
  expect(exchanged.status()).toBe(200);
  const { id_token, access_token } = await exchanged.json();
  for (const [token, expected] of [[id_token, 401], [access_token, 200]] as const) {
    const result = await request.get(`http://127.0.0.1:8000/v1/workspaces/${workspace}/experiments`,
      { headers: { authorization: `Bearer ${token}` } });
    expect(result.status()).toBe(expected);
  }
  await page.goto("/api/auth/signout");
  await page.getByRole("button", { name: /Sign out/ }).click();
  await page.goto(`/workspaces/${workspace}/experiments`);
  await expect(page.getByRole("alert").filter({ hasText: "session has ended" })).toBeVisible();
});
