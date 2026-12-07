import { decision, type AnalysisRun } from "@/lib/report-contract";

const percent = (value: number | null) => value === null ? "Not estimable" : `${(value * 100).toFixed(2)}%`;
const signed = (value: number) => `${value < 0 ? "−" : "+"}${Math.abs(value * 100).toFixed(2)}`;

export function EvidenceReport({ run }: { run: AnalysisRun }) {
  const report = run.result;
  const guard = decision(report);
  const interval = report.confidence_interval;
  const point = report.risk_difference;
  const minimum = Math.min(0, interval?.[0] ?? 0, point ?? 0);
  const maximum = Math.max(0, interval?.[1] ?? 0, point ?? 0);
  const padding = Math.max(.01, (maximum - minimum) * .1);
  const low = minimum - padding, high = maximum + padding;
  const x = (value: number) => 20 + 560 * (value - low) / (high - low);
  return <section className="evidence-report" aria-labelledby={`report-${run.id}`}>
    <div className="section-label"><h2 id={`report-${run.id}`}>EvidenceGuard / Run {run.run_number}</h2><strong className="source-label">{report.data_source}</strong></div>
    {report.data_source === "OBSERVED" && <p className="notice">Observed provenance is declared by the caller; it is not independently attested.</p>}
    <div className={guard.actionable ? "success" : "notice"} data-actionable={guard.actionable}><h3>{guard.title}</h3><p>{guard.explanation}</p><p>Status: {report.status} · Validity: {report.validity}</p></div>
    {report.critical_issues.length > 0 && <section aria-label="Critical evidence issues"><h3>Critical issues</h3><ul>{report.critical_issues.map((issue, i) => <li key={i}>{issue}</li>)}</ul></section>}
    {report.warnings.length > 0 && <section aria-label="Evidence warnings"><h3>Warnings</h3><ul>{report.warnings.map((warning, i) => <li key={i}>{warning}</li>)}</ul></section>}
    <h3>Assigned population / intention to treat</h3>
    <div className="table-scroll" tabIndex={0} role="region" aria-label="Assigned outcome evidence table"><table><caption>Conversions use assigned participants as the denominator.</caption><thead><tr><th scope="col">Arm</th><th scope="col">Assigned</th><th scope="col">Conversions</th><th scope="col">Rate</th><th scope="col">Unknown</th><th scope="col">Completeness</th><th scope="col">Exposed</th></tr></thead><tbody>
      {(["control", "treatment"] as const).map((name) => { const arm = report.arms[name]; return <tr key={name}><th scope="row">{name}</th><td>{arm.assigned}</td><td>{arm.conversions}</td><td>{percent(arm.conversion_rate)}</td><td>{arm.unknown_outcomes}</td><td>{percent(arm.completeness)}</td><td>{arm.exposed ?? "Unavailable"} ({percent(arm.exposure_rate)})</td></tr>; })}
    </tbody></table></div>
    <dl className="metrics"><div><dt>Absolute lift</dt><dd>{point === null ? "Not estimable" : `${signed(point)} percentage points`}</dd></div><div><dt>Relative lift</dt><dd>{report.relative_lift === null ? "Not estimable" : `${signed(report.relative_lift)}%`}</dd></div><div><dt>Newcombe confidence interval</dt><dd>{interval ? `${signed(interval[0])} to ${signed(interval[1])} percentage points` : "Not estimable"}</dd></div></dl>
    {interval && point !== null && <figure><svg role="img" aria-label="Risk difference uncertainty chart" data-low={interval[0]} data-high={interval[1]} viewBox="0 0 600 100" className="uncertainty-chart"><title>Absolute risk difference and full Newcombe interval; percentage point scale</title><line x1={x(0)} x2={x(0)} y1="10" y2="68" stroke="currentColor" strokeDasharray="3 3"/><line x1={x(interval[0])} x2={x(interval[1])} y1="40" y2="40" stroke="currentColor" strokeWidth="4"/><circle cx={x(point)} cy="40" r="6" fill="currentColor"/><text x="20" y="92">{signed(low)} pp</text><text x="580" y="92" textAnchor="end">{signed(high)} pp</text></svg><figcaption>The entire uncertainty interval is shown. Zero is the dashed line; the dot is the computed absolute lift.</figcaption></figure>}
    <dl className="metrics"><div><dt>Primary test</dt><dd>{report.primary_test?.method ?? "Unavailable"}</dd></div><div><dt>p-value</dt><dd>{report.primary_test?.p_value.toPrecision(6) ?? "Unavailable"}</dd></div><div><dt>Sample ratio mismatch p-value</dt><dd>{report.srm_p_value.toPrecision(6)}</dd></div><div><dt>Exposure rate difference</dt><dd>{report.exposure_rate_difference === null ? "Unavailable" : `${signed(report.exposure_rate_difference)} percentage points`}</dd></div><div><dt>Exposure test p-value</dt><dd>{report.exposure_test?.p_value.toPrecision(6) ?? "Unavailable"}</dd></div><div><dt>Duplicate / ignored events / ignored exposures</dt><dd>{report.duplicate_events} / {report.ignored_events} / {report.ignored_exposures}</dd></div></dl>
    <details className="provenance"><summary>Immutable report provenance</summary><dl><dt>Schema</dt><dd>{run.report_version}</dd><dt>Analyzed at</dt><dd>{report.analysis_at}</dd><dt>Stored at</dt><dd>{run.created_at}</dd><dt>Report SHA-256</dt><dd><code>{run.report_hash}</code></dd><dt>Configuration SHA-256</dt><dd><code>{report.configuration_hash}</code></dd></dl></details>
  </section>;
}
