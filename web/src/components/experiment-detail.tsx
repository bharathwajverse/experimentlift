"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, ClientError } from "@/lib/client";
import { experimentEnvelope, revisionEnvelope, revisionPage, membershipEnvelope, type Experiment, type Revision } from "@/lib/contract";

export function ExperimentDetail({ workspaceId, experimentId }: { workspaceId: string; experimentId: string }) {
  const [experiment, setExperiment] = useState<Experiment | null>(null);
  const [revisions, setRevisions] = useState<Revision[]>([]);
  const [nextCursor, setNextCursor] = useState<number | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [threshold, setThreshold] = useState("0.01");
  const [role, setRole] = useState<"owner" | "member" | null>(null);
  const base = `/api/workspaces/${workspaceId}/experiments/${experimentId}`;

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [membership, item, page] = await Promise.all([
        api(`/api/workspaces/${workspaceId}/membership`, membershipEnvelope),
        api(base, experimentEnvelope), api(`${base}/revisions`, revisionPage),
      ]);
      setRole(membership.data.role); setExperiment(item.data); setRevisions(page.data); setNextCursor(page.pagination.next_cursor);
    } catch (cause) {
      setRole(null); setExperiment(null); setRevisions([]);
      setError(cause instanceof ClientError && cause.status === 401 ? "Your session has ended. Sign in again." :
        cause instanceof ClientError && cause.status === 404 ? "This experiment is not available to your account." :
        "Experiment details could not be loaded.");
    } finally { setLoading(false); }
  }, [base, workspaceId]);
  useEffect(() => { void load(); }, [load]);

  async function loadMore() {
    if (nextCursor === null || loadingMore) return;
    setLoadingMore(true); setError("");
    try {
      const page = await api(`${base}/revisions?cursor=${nextCursor}`, revisionPage);
      setRevisions((current) => [...current, ...page.data.filter((item) => !current.some((existing) => existing.id === item.id))]);
      setNextCursor(page.pagination.next_cursor);
    } catch { setError("More revisions could not be loaded. Please retry."); }
    finally { setLoadingMore(false); }
  }

  async function createDraft(event: React.FormEvent) {
    event.preventDefault(); setStatus(""); setError("");
    const start = new Date(Date.now() - 60_000).toISOString();
    const end = new Date(Date.now() + 14 * 24 * 60 * 60_000).toISOString();
    try {
      await api(`${base}/revisions`, revisionEnvelope, { method: "POST", body: {
        allocation: { control: 0.5, treatment: 0.5 }, practical_threshold: Number(threshold),
        started_at: start, ends_at: end,
      } });
      setStatus("Draft revision created. Review it before activation."); await load();
    } catch (cause) {
      setError(cause instanceof ClientError && cause.status === 403 ? "Only workspace owners can prepare revisions." :
        cause instanceof ClientError ? cause.message : "Draft could not be created.");
    }
  }

  async function activate(revisionId: string) {
    setStatus(""); setError("");
    try {
      await api(`${base}/revisions/${revisionId}/activate`, revisionEnvelope, { method: "POST", body: {} });
      setStatus("Revision activated."); await load();
    } catch (cause) { setError(cause instanceof ClientError ? cause.message : "Revision could not be activated."); }
  }

  return <div className="page-shell">
    <div className="breadcrumbs"><Link href="/">Workspace access</Link><span aria-hidden="true">/</span><Link href={`/workspaces/${workspaceId}/experiments`}>Experiments</Link><span aria-hidden="true">/</span><span>Detail</span></div>
    <div className="section-heading"><div><p className="eyebrow">03 / CAMPAIGN WORKSPACE</p><h1>{experiment?.experiment_key ?? "Experiment"}<span className="accent">.</span></h1><p>Every revision is a deliberate record.</p></div><span className="ledger-stamp" aria-hidden="true">EL<br/>/03</span></div>
    {loading && <p role="status" className="notice">Loading experiment…</p>}
    {error && <p role="alert" className="form-error">{error} {error.includes("session") && <a href="/api/auth/signin">Sign in</a>}</p>}
    {status && <p role="status" className="success">{status}</p>}
    {!loading && experiment && <div className="content-grid"><section aria-labelledby="revisions-title"><div className="section-label"><h2 id="revisions-title">Revision history</h2><span>IMMUTABLE RECORD</span></div>
      {revisions.length === 0 && <div className="empty-state"><span aria-hidden="true">○</span><h3>No revisions yet.</h3><p>Prepare a draft to define the allocation and measurement window.</p></div>}
      {revisions.map((revision) => <article className="revision-card" key={revision.id}><div><p className="eyebrow">REVISION {String(revision.number).padStart(2, "0")}</p><h3>{revision.state}</h3><p>Configuration hash <code>{revision.configuration_hash.slice(0, 12)}…</code></p></div>
        {revision.state === "draft" && role === "owner" && <button onClick={() => void activate(revision.id)}>Activate revision <span aria-hidden="true">→</span></button>}</article>)}
      {nextCursor !== null && <button disabled={loadingMore} onClick={() => void loadMore()}>{loadingMore ? "Loading revisions…" : "Load more revisions"}</button>}
    </section>{role === "owner" ? <aside className="create-panel"><p className="eyebrow">MEASUREMENT DESIGN</p><h2>Prepare a draft</h2><p>A balanced two-arm synthetic template with a 14-day window. Review all settings before activation.</p><form onSubmit={createDraft}>
      <label htmlFor="threshold">Practical effect threshold</label><input id="threshold" type="number" min="0" max="1" step="0.001" value={threshold} onChange={(event) => setThreshold(event.target.value)} required />
      <div className="allocation-note"><span>CONTROL 50%</span><span>TREATMENT 50%</span></div>
      <button type="submit">Create draft <span aria-hidden="true">↗</span></button></form><p className="fine-print">Only workspace owners can change revisions. Drafts do not activate automatically.</p></aside> : <aside className="create-panel"><p className="eyebrow">MEMBER ACCESS</p><h2>Read-only history</h2><p>You can review revisions. An owner prepares and activates them.</p></aside>}</div>}
  </div>;
}
