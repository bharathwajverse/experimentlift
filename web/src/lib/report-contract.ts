import { z } from "zod";
import { uuid } from "./contract";

const finite = z.number().finite();
const count = z.number().int().nonnegative();
const rate = finite.min(0).max(1);
const digest = z.string().regex(/^[a-f0-9]{64}$/);
const source = z.enum(["SYNTHETIC", "OBSERVED"]);
const arm = z.strictObject({ assigned: count, conversions: count, non_conversions: count,
  unknown_outcomes: count, conversion_rate: rate.nullable(), completeness: rate,
  exposed: count.nullable(), exposure_rate: rate.nullable() });
const test = z.strictObject({ method: z.enum(["score", "fisher_exact"]), statistic: finite.nullable(), p_value: rate });
const interval = z.tuple([finite.min(-1).max(1), finite.min(-1).max(1)]).refine(([low, high]) => low <= high);

export const analysisReport = z.strictObject({
  report_version: z.literal("0.2"), data_source: source, experiment_key: z.string().min(1),
  experiment_revision: z.number().int().positive(), configuration_hash: digest,
  status: z.enum(["COMPLETE", "PROVISIONAL", "INVALID"]), validity: z.enum(["VALID", "INVALID"]),
  verdict: z.enum(["win", "loss", "inconclusive"]), arms: z.strictObject({ control: arm, treatment: arm }),
  risk_difference: finite.min(-1).max(1).nullable(), relative_lift: finite.nullable(),
  confidence_interval: interval.nullable(), wald_confidence_interval: z.tuple([finite, finite]).refine(([low, high]) => low <= high).nullable(),
  primary_test: test.nullable(), srm_p_value: rate, exposure_rate_difference: finite.nullable(),
  exposure_test: test.nullable(), duplicate_events: count, ignored_events: count, ignored_exposures: count,
  critical_issues: z.array(z.string()), warnings: z.array(z.string()), analysis_at: z.iso.datetime({ offset: true }),
});
export const analysisRun = z.strictObject({ id: uuid, workspace_id: uuid, experiment_id: uuid,
  revision_id: uuid, run_number: z.number().int().positive(), report_version: z.literal("0.2"),
  data_source: source, result: analysisReport, report_hash: digest, created_at: z.iso.datetime({ offset: true }),
}).refine((run) => run.report_version === run.result.report_version && run.data_source === run.result.data_source,
  "Report provenance must match its immutable record");
export const analysisEnvelope = z.strictObject({ success: z.literal(true), data: analysisRun, error: z.null() });
export const analysisPage = z.strictObject({ success: z.literal(true), data: z.array(analysisRun).max(100), error: z.null(),
  pagination: z.strictObject({ next_cursor: z.number().int().positive().nullable() }) });
export const planningInput = z.strictObject({ baseline_conversion: finite.min(.000001).max(.999999),
  treatment_conversion: finite.min(.000001).max(.999999), power: finite.min(.5).max(.999999),
  alpha: finite.min(.000001).max(.5) });
export const planningEnvelope = z.strictObject({ success: z.literal(true), error: z.null(), data: z.strictObject({
  inputs: planningInput, sample_size_per_arm: z.number().int().positive(), total_sample_size: z.number().int().positive(),
  method: z.literal("two-sided-two-proportion-normal-approximation"), version: z.literal("1.0"), caveat: z.string(),
}) });
export type AnalysisRun = z.infer<typeof analysisRun>;
export type AnalysisReport = z.infer<typeof analysisReport>;
export type PlanningResult = z.infer<typeof planningEnvelope>["data"];

function consistentEvidence(report: AnalysisReport): boolean {
  const close = (a: number, b: number) => Math.abs(a - b) < 1e-8;
  for (const arm of Object.values(report.arms)) {
    if (arm.unknown_outcomes > 0) return false;
    if (arm.conversions + arm.non_conversions + arm.unknown_outcomes !== arm.assigned) return false;
    // A revision may explicitly infer absent outcomes as non-conversions;
    // completeness still reports only observed outcomes in that policy.
    if (arm.completeness > (arm.assigned ? (arm.assigned - arm.unknown_outcomes) / arm.assigned : 0) + 1e-8) return false;
    if (arm.assigned === 0 ? arm.conversion_rate !== null : arm.conversion_rate === null || !close(arm.conversion_rate, arm.conversions / arm.assigned)) return false;
  }
  if (report.risk_difference === null || !report.confidence_interval || !report.primary_test) return false;
  const control = report.arms.control.conversion_rate, treatment = report.arms.treatment.conversion_rate;
  if (control === null || treatment === null || !close(report.risk_difference, treatment - control)) return false;
  if (control === 0 ? report.relative_lift !== null : report.relative_lift === null || !close(report.relative_lift, (treatment - control) / control)) return false;
  if (report.risk_difference < report.confidence_interval[0] || report.risk_difference > report.confidence_interval[1]) return false;
  if (report.verdict === "win" && (report.risk_difference <= 0 || report.confidence_interval[0] <= 0)) return false;
  if (report.verdict === "loss" && (report.risk_difference >= 0 || report.confidence_interval[1] >= 0)) return false;
  return true;
}

export function decision(report: AnalysisReport): { title: string; explanation: string; actionable: boolean } {
  if (report.validity === "INVALID" || report.status === "INVALID" || report.critical_issues.length > 0) {
    return { title: "Evidence blocked", explanation: "Resolve the critical evidence issues before making a decision.", actionable: false };
  }
  if (report.status !== "COMPLETE") {
    return { title: "Measurement window incomplete", explanation: "This provisional report cannot support an action. Wait for the planned window to finish.", actionable: false };
  }
  if (!consistentEvidence(report)) {
    return { title: "Evidence blocked", explanation: "The report is missing required evidence or contains contradictory values. No action is supported.", actionable: false };
  }
  return report.verdict === "inconclusive"
    ? { title: "Inconclusive", explanation: "The computed evidence does not establish a practical win or loss.", actionable: false }
    : { title: report.verdict === "win" ? "Treatment win" : "Treatment loss",
      explanation: "This is the backend's completed, valid experiment verdict. Review warnings and the planned practical threshold before acting.", actionable: true };
}
