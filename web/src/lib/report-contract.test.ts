import { expect, it } from "vitest";
import { analysisRun, decision } from "./report-contract";
import { referenceRun } from "./report-fixture";
it("requires exact schema, digest and consistent declared provenance", () => {
  expect(analysisRun.parse(referenceRun)).toEqual(referenceRun);
  for (const replacement of [{ report_version: "future" }, { report_hash: "" }, { data_source: "OBSERVED" },
    { result: { ...referenceRun.result, configuration_hash: "missing" } }]) {
    expect(analysisRun.safeParse({ ...referenceRun, ...replacement }).success).toBe(false);
  }
});
it("retains full secondary Wald intervals that can extend beyond physical risk bounds", () => {
  expect(analysisRun.safeParse({ ...referenceRun, result: { ...referenceRun.result,
    wald_confidence_interval: [-1.2, 1.2] } }).success).toBe(true);
});
it("allows consistent completed win/loss while blocking reversed or internally inconsistent values", () => {
  const win = { ...referenceRun.result, verdict: "win" as const, confidence_interval: [.01, .2] as [number, number] };
  expect(decision(win).actionable).toBe(true);
  expect(decision({ ...win, risk_difference: -.1 }).actionable).toBe(false);
  expect(decision({ ...win, arms: { ...win.arms, control: { ...win.arms.control, assigned: 99 } } }).actionable).toBe(false);
  const loss = { ...win, verdict: "loss" as const, arms: { control: win.arms.treatment, treatment: win.arms.control },
    risk_difference: -.1, relative_lift: -1 / 3, confidence_interval: [-.2, -.01] as [number, number] };
  expect(decision(loss).actionable).toBe(true);
});
