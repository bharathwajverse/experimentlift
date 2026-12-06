import { ExperimentDetail } from "@/components/experiment-detail";

export default async function DetailPage({ params }: { params: Promise<{ workspaceId: string; experimentId: string }> }) {
  return <ExperimentDetail {...await params} />;
}
