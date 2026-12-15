import { Suspense } from "react";
import { ChatWorkspace } from "@/components/chat/chat-workspace";

export default async function ConversationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <Suspense fallback={<div className="loading-panel">Loading conversation…</div>}><ChatWorkspace routeConversationId={id} /></Suspense>;
}
