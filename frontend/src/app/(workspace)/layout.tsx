import { Suspense } from "react";
import { AppShell } from "@/components/layout/app-shell";

export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  return <Suspense fallback={<div className="loading-panel">Opening KnowFlow AI…</div>}><AppShell>{children}</AppShell></Suspense>;
}
