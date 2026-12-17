import { Workbench } from "@/components/agent/workbench";

export default async function SessionDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <Workbench initialView="sessions" initialSessionId={decodeURIComponent(id)} />;
}
