import { WorkspaceDashboard } from "@/components/workspace-dashboard";

export default async function ExperimentsPage({ params }: { params: Promise<{ workspaceId: string }> }) {
  const { workspaceId } = await params;
  return <WorkspaceDashboard workspaceId={workspaceId} />;
}
