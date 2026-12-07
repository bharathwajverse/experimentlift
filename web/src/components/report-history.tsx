"use client";

import { useEffect, useRef, useState } from "react";
import { api, ClientError } from "@/lib/client";
import { analysisEnvelope, analysisPage, type AnalysisRun } from "@/lib/report-contract";
import { EvidenceReport } from "./evidence-report";

export function ReportHistory({ base, revisionId, canWrite }: { base: string; revisionId: string; canWrite: boolean }) {
  const [runs, setRuns] = useState<AnalysisRun[]>([]);
  const [selected, setSelected] = useState<AnalysisRun | null>(null);
  const [cursor, setCursor] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [creating, setCreating] = useState(false);
  const [source, setSource] = useState<"SYNTHETIC" | "OBSERVED">("SYNTHETIC");
  const [error, setError] = useState("");
  const sequence = useRef(0);
  const selection = useRef(0);
  const listEpoch = useRef(0);
  const endpoint = `${base}/revisions/${revisionId}/analyses`;
  useEffect(() => {
    const request = ++sequence.current; selection.current += 1;
    const epoch = ++listEpoch.current;
    setRuns([]); setSelected(null); setCursor(null); setLoading(true); setError(""); setCreating(false); setLoadingMore(false);
    void api(endpoint, analysisPage).then((page) => {
      if (request !== sequence.current || epoch !== listEpoch.current) return;
      setRuns(page.data); setCursor(page.pagination.next_cursor);
    }).catch((cause) => { if (request === sequence.current && epoch === listEpoch.current) setError(message(cause)); })
      .finally(() => { if (request === sequence.current && epoch === listEpoch.current) setLoading(false); });
    return () => { sequence.current += 1; selection.current += 1; };
  }, [endpoint]);
  function message(cause: unknown) {
    return cause instanceof ClientError && cause.status === 401 ? "Your session has ended. Sign in again."
      : cause instanceof ClientError && cause.status === 404 ? "This report is unavailable to your account."
      : "Evidence could not be loaded or did not match the supported report schema. Please retry.";
  }
  async function choose(id: string) {
    const request = ++selection.current; const revision = sequence.current;
    setSelected(null); setError("");
    try { const response = await api(`${endpoint}/${id}`, analysisEnvelope);
      if (request === selection.current && revision === sequence.current) setSelected(response.data);
    } catch (cause) { if (request === selection.current && revision === sequence.current) setError(message(cause)); }
  }
  async function more() {
    if (cursor === null || loadingMore || creating) return;
    const revision = sequence.current; const epoch = listEpoch.current; setLoadingMore(true); setError("");
    try { const page = await api(`${endpoint}?cursor=${cursor}`, analysisPage);
      if (revision !== sequence.current || epoch !== listEpoch.current) return;
      setRuns((current) => [...current, ...page.data.filter((run) => !current.some((existing) => existing.id === run.id))]);
      setCursor(page.pagination.next_cursor);
    } catch (cause) { if (revision === sequence.current && epoch === listEpoch.current) setError(message(cause)); }
    finally { if (revision === sequence.current && epoch === listEpoch.current) setLoadingMore(false); }
  }
  async function generate() {
    if (creating || loading) return;
    const revision = sequence.current; const selectedRequest = ++selection.current;
    const epoch = ++listEpoch.current; setLoadingMore(false);
    setCreating(true); setError(""); setSelected(null);
    try { const response = await api(endpoint, analysisEnvelope, { method: "POST", body: { data_source: source } });
      if (revision !== sequence.current) return;
      if (selectedRequest === selection.current) setSelected(response.data);
      // Reset the list to its first immutable page; new high-numbered runs may
      // lie beyond that page and remain visible as the explicitly selected run.
      const page = await api(endpoint, analysisPage);
      if (revision === sequence.current && epoch === listEpoch.current) { setRuns(page.data); setCursor(page.pagination.next_cursor); }
    } catch (cause) { if (revision === sequence.current) setError(message(cause)); }
    finally { if (revision === sequence.current) setCreating(false); }
  }
  return <section className="report-history" aria-labelledby="report-history-title"><div className="section-label"><h2 id="report-history-title">Versioned reports</h2><span>COMPUTED EVIDENCE</span></div>
    {canWrite && <div className="report-actions"><label htmlFor="report-source">Report data source</label><select id="report-source" value={source} onChange={(e) => setSource(e.target.value as "SYNTHETIC" | "OBSERVED")}><option value="SYNTHETIC">SYNTHETIC — demo evidence</option><option value="OBSERVED">OBSERVED — caller-declared</option></select><p>Declare the provenance of the stored outcomes. This label is not independent attestation.</p><button disabled={creating || loading} onClick={() => void generate()}>{creating ? "Computing report…" : "Compute new report"}</button></div>}
    {loading && <p role="status">Loading report history…</p>}
    {error && <p role="alert" className="form-error">{error}</p>}
    {!loading && runs.length === 0 && !error && <p>No analysis runs yet. An owner can compute a report from stored evidence.</p>}
    <ul className="run-list">{runs.map((run) => <li key={run.id}><button aria-pressed={selected?.id === run.id} onClick={() => void choose(run.id)}>View run {run.run_number}</button><span>{run.data_source} · {run.result.status} · {run.created_at}</span></li>)}</ul>
    {cursor !== null && <button disabled={loadingMore || creating} onClick={() => void more()}>{loadingMore ? "Loading more runs…" : "Load more reports"}</button>}
    {selected && <EvidenceReport run={selected} />}
  </section>;
}
