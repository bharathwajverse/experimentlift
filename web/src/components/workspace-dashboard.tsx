"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, ClientError } from "@/lib/client";
import { experimentEnvelope, experimentPage, membershipEnvelope, type Experiment } from "@/lib/contract";
import { ExperimentCard } from "./experiment-card";

type Page = { data: Experiment[]; pagination: { next_cursor: string | null } };

export function WorkspaceDashboard({ workspaceId }: { workspaceId: string }) {
  const [page, setPage] = useState<Page | null>(null);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<"owner" | "member" | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const base = `/api/workspaces/${workspaceId}/experiments`;

  const load = useCallback(async (next: string | null) => {
    setLoading(true); setError("");
    try {
      const query = next ? `?cursor=${encodeURIComponent(next)}` : "";
      const [membership, result] = await Promise.all([
        api(`/api/workspaces/${workspaceId}/membership`, membershipEnvelope),
        api(`${base}${query}`, experimentPage),
      ]);
      setRole(membership.data.role); setPage(result); setCursor(next);
    } catch (cause) {
      setRole(null); setPage(null);
      setError(cause instanceof ClientError && cause.status === 401 ? "Your session has ended. Sign in again." :
        cause instanceof ClientError && cause.status === 404 ? "This workspace is unavailable to your account." :
        "Experiments could not be loaded. Try again.");
    } finally { setLoading(false); }
  }, [base, workspaceId]);

  useEffect(() => { void load(null); }, [load]);

  async function create(event: React.FormEvent) {
    event.preventDefault(); setStatus(""); setError("");
    try {
      await api(base, experimentEnvelope, { method: "POST", body: { experiment_key: name } });
      setName(""); setStatus("Experiment created."); await load(null);
    } catch (cause) {
      setError(cause instanceof ClientError && cause.status === 403 ? "Only workspace owners can create experiments." :
        cause instanceof ClientError ? cause.message : "Experiment could not be created.");
    }
  }

  return <div className="page-shell">
    <div className="breadcrumbs"><Link href="/">Workspace access</Link><span aria-hidden="true">/</span><span>Experiments</span></div>
    <div className="section-heading"><div><p className="eyebrow">02 / EXPERIMENT INDEX</p><h1>Experiments<span className="accent">.</span></h1><p>Find the work. Follow the evidence.</p></div><span className="ledger-stamp" aria-hidden="true">EL<br/>/02</span></div>
    <div className="workspace-id"><span>WORKSPACE</span><code>{workspaceId}</code></div>
    <div className="content-grid"><section aria-labelledby="list-title"><div className="section-label"><h2 id="list-title">Your studies</h2><span>{page?.data.length ?? 0} ON THIS PAGE</span></div>
      {loading && <p role="status" className="notice">Loading experiments…</p>}
      {error && <p role="alert" className="form-error">{error} {error.includes("session") && <a href="/api/auth/signin">Sign in</a>}</p>}
      {!loading && !error && page?.data.length === 0 && <div className="empty-state"><span aria-hidden="true">○</span><h3>No experiments yet.</h3><p>Create a first study when you are ready to define the question.</p></div>}
      {!loading && page?.data.map((record, index) => <ExperimentCard key={record.id} record={record} workspaceId={workspaceId} index={index} />)}
      {page?.pagination.next_cursor && <button className="text-button" onClick={() => void load(page.pagination.next_cursor)} disabled={loading}>Next page <span aria-hidden="true">→</span></button>}
      {cursor && <button className="text-button" onClick={() => void load(null)} disabled={loading}>First page</button>}
    </section>{role === "owner" ? <aside className="create-panel"><p className="eyebrow">START SOMETHING MEASURABLE</p><h2>New experiment</h2><p>Give your study a short, stable key. You can prepare its first revision next.</p>
      <form onSubmit={create}><label htmlFor="experiment-key">Experiment key</label><input id="experiment-key" value={name} onChange={(event) => setName(event.target.value)} required maxLength={128} placeholder="signup-message-test"/><button type="submit" disabled={!name.trim()}>Create experiment <span aria-hidden="true">↗</span></button></form>
      {status && <p role="status" className="success">{status}</p>}
      <p className="fine-print">Workspace owners can create and revise. Members can review existing work.</p>
    </aside> : role === "member" ? <aside className="create-panel"><p className="eyebrow">MEMBER ACCESS</p><h2>Read-only workspace</h2><p>You can review experiments here. An owner prepares new studies and revisions.</p></aside> : null}</div>
  </div>;
}
