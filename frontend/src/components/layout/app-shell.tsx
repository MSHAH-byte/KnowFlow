"use client";

import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { FileText, History, LayoutDashboard, LogOut, Menu, MessageSquareText, Plus, Settings, Sparkles, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useWorkspace } from "@/context/workspace-context";
import { logoutOwner, usesHttpApi } from "@/lib/api";

const navigation = [
  { label: "Overview", href: "/dashboard", icon: LayoutDashboard },
  { label: "Documents", href: "/documents", icon: FileText },
  { label: "AI chat", href: "/chat", icon: MessageSquareText },
  { label: "History", href: "/history", icon: History },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [authError, setAuthError] = useState("");
  const { documents, conversations, settings, loadError, refreshWorkspace } = useWorkspace();
  const initials = settings.displayName.split(/\s+/).filter(Boolean).map((part) => part[0]).slice(0, 2).join("").toUpperCase() || "KF";
  const title = navigation.find((item) => pathname.startsWith(item.href))?.label ?? (pathname === "/settings" ? "Settings" : "Research");

  async function signOut() {
    setAuthError("");
    try {
      await logoutOwner();
      router.replace("/login");
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Sign-out failed.");
    }
  }

  return <div className="app-shell">
    <div className={`sidebar-backdrop ${mobileOpen ? "is-visible" : ""}`} onClick={() => setMobileOpen(false)} />
    <aside className={`sidebar ${mobileOpen ? "sidebar-open" : ""}`}>
      <div className="brand-row"><Link href="/dashboard" className="brand-mark"><Image className="brand-image" src="/brand-mark.svg" alt="" width={31} height={31} priority /><span className="brand-name">knowflow<span>ai</span></span></Link><button aria-label="Close menu" className="icon-button mobile-close" onClick={() => setMobileOpen(false)}><X size={18} /></button></div>
      <div className="workspace-switch"><span className="workspace-avatar">{settings.workspaceName.slice(0, 1).toUpperCase()}</span><span className="workspace-label"><b>{settings.workspaceName}</b><small>Free workspace</small></span></div>
      <div className="nav-caption">WORKSPACE</div>
      <nav className="primary-nav" aria-label="Primary navigation">{navigation.map(({ label, href, icon: Icon }) => <Link key={href} href={href} onClick={() => setMobileOpen(false)} className={`nav-link ${pathname.startsWith(href) ? "nav-active" : ""}`}><Icon size={17} strokeWidth={1.8} /><span>{label}</span>{label === "Documents" && <span className="nav-count">{documents.filter((d) => d.status !== "deleted").length}</span>}</Link>)}</nav>
      <div className="sidebar-section-head"><span>YOUR DOCUMENTS</span><Link href="/documents" className="icon-button small-icon" aria-label="Add documents"><Plus size={16} /></Link></div>
      <div className="sidebar-docs">{documents.filter((d) => d.status !== "deleted").slice(0, 5).map((document) => <Link className="sidebar-doc" href={document.status === "indexed" ? `/chat?docId=${document.id}` : "/documents"} key={document.id}><span className={`pdf-mini pdf-${document.color}`}>PDF</span><span className="sidebar-doc-name">{document.name.replace(/\.pdf$/i, "")}</span><span className={`mini-dot dot-${document.status}`} title={document.status} /></Link>)}{documents.length === 0 && <p className="sidebar-empty">Your library is empty.</p>}</div>
      <div className="sidebar-spacer" />
      {conversations.slice(0, 2).length > 0 && <div className="sidebar-recent"><div className="nav-caption">RECENT CHATS</div>{conversations.slice(0, 2).map((chat) => <Link href={`/chat/${chat.id}`} key={chat.id} className="recent-chat-link"><MessageSquareText size={14} /><span>{chat.title}</span></Link>)}</div>}
      <Link href="/settings" className={`nav-link settings-link ${pathname === "/settings" ? "nav-active" : ""}`}><Settings size={17} strokeWidth={1.8} /><span>Settings</span></Link>
      <div className="profile-card"><div className="profile-avatar">{initials}</div><div className="profile-copy"><b>{settings.displayName}</b><small>Personal workspace</small></div>{usesHttpApi && <button className="icon-button" aria-label="Sign out" title="Sign out" onClick={() => void signOut()}><LogOut size={16} /></button>}</div>
    </aside>
    <div className="main-column">
      <header className="topbar"><button className="icon-button menu-toggle" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Menu size={19} /></button><div className="breadcrumbs"><span>Workspace</span><span className="crumb-sep">/</span><b>{title}</b></div><div className="topbar-right"><span className="demo-pill"><span /> {usesHttpApi ? "Connected workspace" : "Demo workspace"}</span><Link href="/documents" className="button button-primary button-sm"><Plus size={15} /> Add documents</Link></div></header>
      <main className="main-content">{authError && <div className="error-callout" role="alert">{authError}</div>}{loadError && <div className="error-callout" role="alert">{loadError}<button className="text-button" onClick={() => void refreshWorkspace()}>Retry</button></div>}{children}</main>
      <footer className="demo-footer"><Sparkles size={13} /> {usesHttpApi ? "KnowFlow AI · Grounded answers from your documents" : "KnowFlow AI demo · Uploads and answers are simulated"}</footer>
    </div>
  </div>;
}
