"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { safeWorkspaceId } from "@/lib/security";

export function WorkspaceEntry() {
  const [workspace, setWorkspace] = useState("");
  const [error, setError] = useState("");
  const router = useRouter();
  return <form onSubmit={(event) => { event.preventDefault();
    try { router.push(`/workspaces/${safeWorkspaceId(workspace)}/experiments`); setError(""); }
    catch { setError("Enter a valid workspace ID."); }
  }}>
    <label htmlFor="workspace">Workspace ID</label>
    <div className="input-row"><input id="workspace" value={workspace} onChange={(event) => setWorkspace(event.target.value)} required autoComplete="off" placeholder="00000000-0000-0000-0000-000000000000"/><button type="submit">Open workspace <span aria-hidden="true">→</span></button></div>
    {error && <p role="alert" className="form-error">{error}</p>}
  </form>;
}
