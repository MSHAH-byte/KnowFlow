import { Suspense } from "react";
import { AppShell } from "@/components/layout/app-shell";
import { WorkspaceProvider } from "@/context/workspace-context";

export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  return <WorkspaceProvider><Suspense fallback={<div className="loading-panel">Opening KnowFlow AI…</div>}><AppShell>{children}</AppShell></Suspense></WorkspaceProvider>;
}
