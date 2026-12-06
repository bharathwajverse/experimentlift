import { encode } from "@auth/core/jwt";
import AxeBuilder from "@axe-core/playwright";
import { test, expect, type BrowserContext } from "@playwright/test";
const workspace = "22222222-2222-4222-8222-222222222222";
const experiment = (suffix: number) => `66666666-6666-4666-8666-${String(suffix).padStart(12, "0")}`;
async function signIn(context: BrowserContext) {
  const token = await encode({ token: { backendAccessToken: "owner", backendExpiresAt: Math.floor(Date.now() / 1000) + 300 },
    secret: process.env.AUTH_SECRET!, salt: "authjs.session-token" });
  await context.addCookies([{ name: "authjs.session-token", value: token, url: "http://127.0.0.1:3000", httpOnly: true, sameSite: "Lax" }]);
}
for (const scenario of [{ suffix: 61, title: "Inconclusive" }, { suffix: 62, title: "Evidence blocked" },
  { suffix: 63, title: "Measurement window incomplete" }, { suffix: 64, title: "Inconclusive" }]) {
  test(`computed ${scenario.suffix} evidence remains correctly guarded after reload`, async ({ page, context }) => {
    await signIn(context);
    await page.goto(`/workspaces/${workspace}/experiments/${experiment(scenario.suffix)}`);
    await page.getByRole("button", { name: "View reports for revision 1" }).click();
    await page.getByRole("button", { name: "Compute new report" }).click();
    await expect(page.getByRole("heading", { name: scenario.title, exact: true })).toBeVisible();
    await expect(page.getByText("SYNTHETIC", { exact: true })).toBeVisible();
    await expect(page.getByText("Treatment win", { exact: true })).toHaveCount(0);
    if (scenario.suffix === 61) {
      await expect(page.getByText("+10.00 percentage points", { exact: true })).toBeVisible();
      await expect(page.getByText("+50.00%", { exact: true })).toBeVisible();
      await expect(page.getByText("−2.02 to +21.67 percentage points", { exact: true })).toBeVisible();
      await expect(page.getByLabel("Risk difference uncertainty chart")).toHaveAttribute("data-low", /^-0\.020249/);
    }
    if (scenario.suffix === 64) {
      await expect(page.getByText("Not estimable", { exact: true })).toBeVisible();
      await expect(page.getByText("fisher_exact", { exact: true })).toBeVisible();
      await expect(page.getByText("0.230769", { exact: true })).toBeVisible();
    }
    const report = page.getByRole("heading", { name: /EvidenceGuard \/ Run/ });
    const runLabel = await report.textContent();
    await page.reload();
    await page.getByRole("button", { name: "View reports for revision 1" }).click();
    const runNumber = runLabel!.match(/Run (\d+)/)![1];
    const runButton = page.getByRole("button", { name: `View run ${runNumber}`, exact: true });
    await runButton.focus(); await page.keyboard.press("Enter");
    await expect(page.getByRole("heading", { name: scenario.title, exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: runLabel!, exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  });
}
