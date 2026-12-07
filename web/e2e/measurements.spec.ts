import { encode } from "@auth/core/jwt";
import { test, expect } from "@playwright/test";
import os from "node:os";

test("production workspace page records initial navigation cost", async ({ page, context, browser }, testInfo) => {
  test.skip(testInfo.project.name !== "desktop", "One defined desktop measurement environment");
  const token = await encode({
    token: { backendAccessToken: "member", backendExpiresAt: Math.floor(Date.now() / 1000) + 300 },
    secret: process.env.AUTH_SECRET!, salt: "authjs.session-token",
  });
  await context.addCookies([{ name: "authjs.session-token", value: token,
    url: "http://127.0.0.1:3000", httpOnly: true, sameSite: "Lax" }]);
  const samples = [];
  for (let sample = 0; sample < 5; sample++) {
    await page.goto("/workspaces/22222222-2222-4222-8222-222222222222/experiments");
    await page.waitForLoadState("load");
    await expect(page.getByRole("link", { name: "seeded-study", exact: true })).toBeVisible();
    samples.push(await page.evaluate(() => {
      const navigation = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming;
      const resources = performance.getEntriesByType("resource") as PerformanceResourceTiming[];
      return { ready_ms: performance.now(), load_ms: navigation.loadEventEnd, dom_content_loaded_ms: navigation.domContentLoadedEventEnd,
        response_ms: navigation.responseEnd, document_transfer_bytes: navigation.transferSize,
        resource_transfer_bytes: resources.reduce((sum, resource) => sum + resource.transferSize, 0),
        resource_count: resources.length, rendered_experiment_links: document.querySelectorAll("a[href*='/experiments/']").length };
    }));
  }
  const ordered = samples.map(sample => sample.ready_ms).sort((a, b) => a - b);
  const p50 = ordered[Math.ceil(ordered.length * .5) - 1];
  const p95 = ordered[Math.ceil(ordered.length * .95) - 1];
  expect(samples.every(sample => Number.isFinite(sample.ready_ms) && sample.ready_ms > 0)).toBeTruthy();
  const measurement = { source: "SYNTHETIC", build: "next production start", identity: "encrypted test session; no real OIDC exchange in this measurement",
    fixture: "disposable PostgreSQL browser fixture; at least five seeded experiments; actual rendered count per sample",
    browser: browser.version(), node: process.version, platform: `${os.platform()} ${os.release()} ${os.arch()}`,
    viewport: page.viewportSize(), samples, p50_ready_ms: p50, p95_ready_ms: p95,
    review_target_p95_ms: 5000, review_target_met: p95 < 5000,
    limitation: "Five same-context sequential navigations; first includes cold browser assets, later samples use cache; shared CI runner, no production capacity claim" };
  console.log("M6_PAGE_MEASUREMENT=" + JSON.stringify(measurement));
  await testInfo.attach("synthetic-page-measurement", { body: JSON.stringify(measurement, null, 2), contentType: "application/json" });
});
