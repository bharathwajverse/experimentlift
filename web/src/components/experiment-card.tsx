import Link from "next/link";
import type { Experiment } from "@/lib/contract";

export function ExperimentCard({ record, workspaceId, index }: { record: Experiment; workspaceId: string; index: number }) {
  return <article className="experiment-card">
    <span className="item-number">{String(index + 1).padStart(2, "0")}</span>
    <div><p className="eyebrow">EXPERIMENT / {new Date(record.created_at).toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" })}</p><h3><Link href={`/workspaces/${workspaceId}/experiments/${record.id}`}>{record.experiment_key}</Link></h3></div>
    <span aria-hidden="true" className="arrow">↗</span>
  </article>;
}
