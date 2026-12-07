import { afterEach, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { EvidenceReport } from "./evidence-report";
import { referenceRun } from "@/lib/report-fixture";
afterEach(cleanup);
it("renders independent ITT values and Newcombe uncertainty with correct units", () => {
  render(<EvidenceReport run={referenceRun} />);
  expect(screen.getByRole("region", { name: "Assigned outcome evidence table" }).tabIndex).toBe(0);
  expect(screen.getByText("+10.00 percentage points")).toBeTruthy();
  expect(screen.getByText("+50.00%")).toBeTruthy();
  expect(screen.getByText("−2.02 to +21.67 percentage points")).toBeTruthy();
  expect(screen.getByText("Inconclusive")).toBeTruthy();
  expect(screen.getByText("SYNTHETIC")).toBeTruthy();
  expect(screen.getByLabelText("Risk difference uncertainty chart").getAttribute("data-low")).toBe("-0.02024936");
});
it("blocks an apparent win when critical evidence is invalid", () => {
  render(<EvidenceReport run={{ ...referenceRun, result: { ...referenceRun.result,
    validity: "INVALID", status: "INVALID", verdict: "win", critical_issues: ["Missing outcomes"] } }} />);
  expect(screen.getByText("Evidence blocked")).toBeTruthy();
  expect(screen.queryByText("Treatment win")).toBeNull();
  expect(screen.getByText("Missing outcomes")).toBeTruthy();
});
it("withholds action for a provisional report and renders undefined relative lift honestly", () => {
  render(<EvidenceReport run={{ ...referenceRun, result: { ...referenceRun.result,
    status: "PROVISIONAL", verdict: "win", relative_lift: null } }} />);
  expect(screen.getByText("Measurement window incomplete")).toBeTruthy();
  expect(screen.getByText("Not estimable")).toBeTruthy();
  expect(screen.queryByText("Treatment win")).toBeNull();
});
it("blocks a contradictory completed win without sufficient evidence", () => {
  render(<EvidenceReport run={{ ...referenceRun, result: { ...referenceRun.result,
    verdict: "win", primary_test: null, risk_difference: null, confidence_interval: null } }} />);
  expect(screen.getByText("Evidence blocked")).toBeTruthy();
  expect(screen.queryByText("Treatment win")).toBeNull();
});
it("blocks hidden missing outcomes even if the critical issue list is empty", () => {
  render(<EvidenceReport run={{ ...referenceRun, result: { ...referenceRun.result,
    verdict: "win", confidence_interval: [.01, .2], arms: { ...referenceRun.result.arms,
      control: { ...referenceRun.result.arms.control, non_conversions: 79, unknown_outcomes: 1, completeness: .99 } } } }} />);
  expect(screen.getByText("Evidence blocked")).toBeTruthy();
});
it("blocks a win with contradictory displayed relative lift", () => {
  render(<EvidenceReport run={{ ...referenceRun, result: { ...referenceRun.result,
    verdict: "win", confidence_interval: [.01, .22], relative_lift: -.5 } }} />);
  expect(screen.getByText("Evidence blocked")).toBeTruthy();
});
