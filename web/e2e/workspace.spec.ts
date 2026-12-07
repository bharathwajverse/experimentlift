import { encode } from "@auth/core/jwt";
import AxeBuilder from "@axe-core/playwright";
import { test, expect, type BrowserContext } from "@playwright/test";

const workspace = "22222222-2222-4222-8222-222222222222";
const study = "11111111-1111-4111-8111-111111111111";

async function signIn(context: BrowserContext, subject: "owner" | "member") {
  const token = await encode({ token: { backendAccessToken: subject,
    backendExpiresAt: Math.floor(Date.now() / 1000) + 300 },
    secret: process.env.AUTH_SECRET!, salt: "authjs.session-token" });
  await context.addCookies([{ name: "authjs.session-token", value: token,
    url: "http://127.0.0.1:3000", httpOnly: true, secure: false, sameSite: "Lax" }]);
}

test("owner can create an experiment and activate a draft through real APIs", async ({ page, context }, testInfo) => {
  await signIn(context, "owner");
  await page.goto(`/workspaces/${workspace}/experiments`);
  await expect(page.getByRole("link", { name: "seeded-study" })).toBeVisible();
  const key = `study-${testInfo.project.name}`;
  await page.getByRole("textbox", { name: "Experiment key" }).fill(key);
  await page.getByRole("button", { name: /Create experiment/ }).click();
  await expect(page.getByRole("link", { name: key })).toBeVisible();
  await page.getByRole("link", { name: key }).click();
  await expect(page.getByRole("heading", { name: key })).toBeVisible();
  await page.getByText("Sample-size planning preview", { exact: true }).click();
  await page.getByRole("button", { name: "Calculate sample size" }).click();
  await expect(page.getByText("1,774 per arm · 3,548 total")).toBeVisible();
  await page.getByLabel("Control allocation (%)", { exact: true }).fill("40");
  await page.getByLabel("Analysis alpha", { exact: true }).fill("0.01");
  await page.getByRole("button", { name: "Review settings" }).click();
  await expect(page.getByRole("heading", { name: "Review this revision" })).toBeVisible();
  await page.getByRole("button", { name: "Create draft" }).click();
  await expect(page.getByRole("heading", { name: "draft", exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Activate revision/ }).click();
  await expect(page.getByRole("heading", { name: "active" })).toBeVisible();
  await page.reload();
  await page.getByText("Revision settings", { exact: true }).click();
  await expect(page.locator("pre")).toContainText('"alpha": 0.01');
  await expect(page.locator("pre")).toContainText('"control": 0.4');
  await page.getByRole("button", { name: "Close revision", exact: true }).click();
  await expect(page.getByRole("heading", { name: "closed" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});

test("members can review but cannot see write controls", async ({ page, context }) => {
  await signIn(context, "member");
  await page.goto(`/workspaces/${workspace}/experiments`);
  await expect(page.getByRole("link", { name: "seeded-study" })).toBeVisible();
  await expect(page.getByText("Read-only workspace")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Experiment key" })).toHaveCount(0);
  await page.getByRole("link", { name: "seeded-study" }).click();
  await expect(page.getByText("Read-only history")).toBeVisible();
  await expect(page.getByRole("button", { name: /Create draft/ })).toHaveCount(0);
  const accessibility = await new AxeBuilder({ page }).analyze();
  expect(accessibility.violations).toEqual([]);
});

test("keyboard users can open a workspace and follow its experiment link", async ({ page, context }) => {
  await signIn(context, "member");
  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await page.getByRole("textbox", { name: "Workspace ID" }).focus();
  await page.keyboard.type(workspace);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("link", { name: "seeded-study" })).toBeVisible();
  await page.getByRole("link", { name: "seeded-study" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "seeded-study" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});

test("foreign workspace and missing session are denied", async ({ page, context }) => {
  await signIn(context, "member");
  await page.goto("/workspaces/33333333-3333-4333-8333-333333333333/experiments");
  await expect(page.getByRole("alert").filter({ hasText: "unavailable to your account" })).toBeVisible();
  await context.clearCookies();
  await page.goto(`/workspaces/${workspace}/experiments`);
  await expect(page.getByRole("alert").filter({ hasText: "session has ended" })).toBeVisible();
});
