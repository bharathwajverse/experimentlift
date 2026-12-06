"use client";

import { useEffect, useRef, useState } from "react";
import { z } from "zod";
import { api, ClientError } from "@/lib/client";
import { createRevision } from "@/lib/input-contract";
import { planningEnvelope, type PlanningResult } from "@/lib/report-contract";

export type RevisionInput = z.infer<typeof createRevision>;
export function SetupWizard({ workspaceId, onCreate }: { workspaceId: string; onCreate: (body: RevisionInput) => Promise<void> }) {
  const [allocation, setAllocation] = useState("50");
  const [threshold, setThreshold] = useState("0.01");
  const [alpha, setAlpha] = useState("0.05");
  const [start, setStart] = useState(() => new Date(Date.now() - 60_000).toISOString());
  const [end, setEnd] = useState(() => new Date(Date.now() + 14 * 86400_000).toISOString());
  const [baseline, setBaseline] = useState("0.10");
  const [target, setTarget] = useState("0.13");
  const [power, setPower] = useState("0.80");
  const [preview, setPreview] = useState<PlanningResult | null>(null);
  const [review, setReview] = useState<RevisionInput | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [planning, setPlanning] = useState(false);
  const requestId = useRef(0);
  useEffect(() => { requestId.current += 1; setPreview(null); setPlanning(false); }, [baseline, target, power, alpha]);
  useEffect(() => () => { requestId.current += 1; }, []);

  function reviewSettings(event: React.FormEvent) {
    event.preventDefault(); setError("");
    try {
      const control = Number(allocation) / 100;
      const body = createRevision.parse({ allocation: { control, treatment: Number((1 - control).toFixed(10)) },
        practical_threshold: Number(threshold), started_at: start, ends_at: end, analysis: { alpha: Number(alpha) } });
      setReview({ ...body, started_at: new Date(body.started_at).toISOString(), ends_at: new Date(body.ends_at).toISOString() });
    } catch { setError("Use positive allocations totaling 100%, a nonnegative threshold, alpha between 0 and 1, and an end after the start. Dates must include Z or an explicit UTC offset."); }
  }
  async function plan() {
    const sequence = ++requestId.current;
    setPlanning(true); setError(""); setPreview(null);
    try {
      const result = await api(`/api/workspaces/${workspaceId}/sample-size-plans`, planningEnvelope, { method: "POST", body: {
        baseline_conversion: Number(baseline), treatment_conversion: Number(target), power: Number(power), alpha: Number(alpha),
      } });
      if (sequence === requestId.current) setPreview(result.data);
    } catch (cause) { if (sequence === requestId.current) setError(cause instanceof ClientError ? cause.message : "Planning preview could not be loaded."); }
    finally { if (sequence === requestId.current) setPlanning(false); }
  }
  async function create() {
    if (!review || busy) return;
    setBusy(true); setError("");
    try { await onCreate(review); setReview(null); }
    catch (cause) { setError(cause instanceof ClientError ? cause.message : "Draft could not be created. Please retry."); }
    finally { setBusy(false); }
  }
  return <aside className="create-panel setup-wizard"><p className="eyebrow">MEASUREMENT DESIGN</p><h2>{review ? "Review this revision" : "Prepare a draft"}</h2>
    {error && <p role="alert" className="form-error">{error}</p>}
    {review ? <><dl className="review-settings"><dt>Control / treatment</dt><dd>{review.allocation.control * 100}% / {review.allocation.treatment * 100}%</dd><dt>Practical threshold</dt><dd>{review.practical_threshold} absolute rate difference</dd><dt>Window (UTC)</dt><dd>{review.started_at} to {review.ends_at}</dd><dt>Analysis alpha</dt><dd>{review.analysis?.alpha}</dd></dl><p>Creating stores an immutable draft. It does not activate it. Planning preview inputs are not stored as an enrollment target.</p><button disabled={busy} onClick={() => setReview(null)}>Back to settings</button><button disabled={busy} onClick={() => void create()}>{busy ? "Creating draft…" : "Create draft"}</button></>
      : <><form onSubmit={reviewSettings}>
        <label htmlFor="control-allocation">Control allocation (%)</label><input id="control-allocation" type="number" min="0.01" max="99.99" step="0.01" value={allocation} onChange={(e) => setAllocation(e.target.value)} required />
        <p>Treatment receives {Number.isFinite(Number(allocation)) ? (100 - Number(allocation)).toFixed(2) : "—"}%.</p>
        <label htmlFor="threshold">Practical effect threshold</label><input id="threshold" type="number" min="0" step="any" value={threshold} onChange={(e) => setThreshold(e.target.value)} required />
        <label htmlFor="analysis-alpha">Analysis alpha</label><input id="analysis-alpha" type="number" min="0.000001" max="0.999999" step="any" value={alpha} onChange={(e) => setAlpha(e.target.value)} required />
        <label htmlFor="window-start">Window start (ISO date with timezone)</label><input id="window-start" value={start} onChange={(e) => setStart(e.target.value)} required />
        <label htmlFor="window-end">Window end (ISO date with timezone)</label><input id="window-end" value={end} onChange={(e) => setEnd(e.target.value)} required />
        <button type="submit">Review settings</button>
      </form><details className="planning-preview"><summary>Sample-size planning preview</summary><p>Equal allocation only. This preview is not saved with the revision and does not prove an effect.</p>
        <label htmlFor="baseline-rate">Baseline conversion rate</label><input id="baseline-rate" type="number" min="0.000001" max="0.999999" step="any" value={baseline} onChange={(e) => setBaseline(e.target.value)} />
        <label htmlFor="target-rate">Target conversion rate</label><input id="target-rate" type="number" min="0.000001" max="0.999999" step="any" value={target} onChange={(e) => setTarget(e.target.value)} />
        <label htmlFor="planning-power">Planning power</label><input id="planning-power" type="number" min="0.5" max="0.999999" step="any" value={power} onChange={(e) => setPower(e.target.value)} />
        <button type="button" disabled={planning} onClick={() => void plan()}>{planning ? "Calculating preview…" : "Calculate sample size"}</button>
        {preview && <div role="status"><p>{preview.sample_size_per_arm.toLocaleString("en-US")} per arm · {preview.total_sample_size.toLocaleString("en-US")} total</p><p>{preview.caveat}</p><p>Method: {preview.method} / {preview.version}</p></div>}
      </details></>}
  </aside>;
}
