import type { AnalysisRun } from "./report-contract";

// Independent numeric reference used only by tests; never imported by UI code.
export const referenceRun: AnalysisRun = {
  id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", workspace_id: "22222222-2222-4222-8222-222222222222",
  experiment_id: "11111111-1111-4111-8111-111111111111", revision_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
  run_number: 1, report_version: "0.2", data_source: "SYNTHETIC", report_hash: "b".repeat(64), created_at: "2026-12-06T00:00:00Z",
  result: { report_version: "0.2", data_source: "SYNTHETIC", experiment_key: "reference-study", experiment_revision: 1,
    configuration_hash: "a".repeat(64), status: "COMPLETE", validity: "VALID", verdict: "inconclusive",
    arms: { control: { assigned: 100, conversions: 20, non_conversions: 80, unknown_outcomes: 0, conversion_rate: .2,
      completeness: 1, exposed: 100, exposure_rate: 1 }, treatment: { assigned: 100, conversions: 30, non_conversions: 70,
      unknown_outcomes: 0, conversion_rate: .3, completeness: 1, exposed: 100, exposure_rate: 1 } },
    risk_difference: .1, relative_lift: .5, confidence_interval: [-.02024936, .21673435],
    wald_confidence_interval: [-.019224, .219224], primary_test: { method: "score", statistic: 1.632993, p_value: .10247 },
    srm_p_value: 1, exposure_rate_difference: 0, exposure_test: { method: "score", statistic: 0, p_value: 1 },
    duplicate_events: 0, ignored_events: 0, ignored_exposures: 0, critical_issues: [], warnings: [], analysis_at: "2026-12-06T00:00:00Z" },
};
