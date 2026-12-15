import { Suspense } from "react";
import { ChatWorkspace } from "@/components/chat/chat-workspace";

export default function ChatPage() {
  return <Suspense fallback={<div className="loading-panel">Opening your research workspace…</div>}><ChatWorkspace /></Suspense>;
}
