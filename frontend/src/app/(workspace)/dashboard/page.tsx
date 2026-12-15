"use client";

import Link from "next/link";
import { ArrowDownRight, ArrowRight, ArrowUpRight, BookOpen, FileText, MessageSquareText, Plus, Sparkles, Upload, Zap } from "lucide-react";
import { useWorkspace } from "@/context/workspace-context";
import { formatBytes, formatDate } from "@/lib/format";
import { StatusBadge } from "@/components/ui/status-badge";

const prompts = ["Summarize the key findings across my documents", "Compare the recommendations in two reports", "What evidence supports the main conclusion?"];

export default function DashboardPage() {
  const { documents, conversations, settings } = useWorkspace();
  const indexed = documents.filter((doc) => doc.status === "indexed");
  const processing = documents.filter((doc) => !["indexed", "failed", "deleted"].includes(doc.status));
  const recentDocs = [...documents].filter((doc) => doc.status !== "deleted").sort((a, b) => b.uploadedAt.localeCompare(a.uploadedAt)).slice(0, 4);
  const recentChats = [...conversations].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt)).slice(0, 3);
  return <div className="page-stack">
    <section className="welcome-card"><div className="welcome-copy"><span className="eyebrow light-eyebrow"><Sparkles size={13} /> YOUR RESEARCH WORKSPACE</span><h1>Good morning, {settings.displayName.trim().split(/\s+/)[0] || "there"} <span>✦</span></h1><p>Your documents are ready when you are. Start with a question, or add new research to your library.</p><div className="welcome-actions"><Link href="/chat" className="button button-white"><MessageSquareText size={16} /> Start a research chat</Link><Link href="/documents" className="welcome-text-link"><Upload size={15} /> Upload documents</Link></div></div><div className="welcome-visual"><div className="orb orb-one" /><div className="orb orb-two" /><div className="floating-card"><div className="float-icon"><BookOpen size={17} /></div><div><b>Knowledge, connected.</b><small>{indexed.length} sources ready to explore</small></div><span className="live-indicator" /></div><div className="floating-stats"><Sparkles size={15} /><span>From your library</span></div></div></section>
    <section className="stats-grid" aria-label="Workspace statistics">
      <StatCard title="Total documents" value={documents.filter((d) => d.status !== "deleted").length} note={`${indexed.length} ready to chat`} icon={<FileText size={17} />} tone="indigo" />
      <StatCard title="Indexed" value={indexed.length} note="Available for research" icon={<BookOpen size={17} />} tone="green" />
      <StatCard title="Processing" value={processing.length} note={processing.length ? "Updates as files process" : "All caught up"} icon={<Zap size={17} />} tone="amber" />
      <StatCard title="Conversations" value={conversations.length} note="Research threads" icon={<MessageSquareText size={17} />} tone="blue" />
    </section>
    <div className="dashboard-columns">
      <section className="panel recent-doc-panel"><div className="panel-heading"><div><h2>Recent documents</h2><p>Your latest additions to the workspace</p></div><Link href="/documents" className="text-link">View library <ArrowRight size={14} /></Link></div>
        {recentDocs.length ? <div className="recent-doc-list">{recentDocs.map((doc) => <div className="recent-doc-row" key={doc.id}><span className={`doc-icon doc-${doc.color}`}><FileText size={17} /></span><div className="recent-doc-main"><b>{doc.name}</b><small>{formatBytes(doc.size)} <i /> {doc.pages} pages · {formatDate(doc.uploadedAt, { month: "short", day: "numeric" })}</small></div><StatusBadge status={doc.status} /><Link href={doc.status === "indexed" ? `/chat?docId=${doc.id}` : "/documents"} className="row-arrow" aria-label={`Open ${doc.name}`}><ArrowRight size={16} /></Link></div>)}</div> : <div className="empty-state compact-empty"><div className="empty-icon"><FileText size={22} /></div><b>Your library is ready</b><p>Add your first PDF to start building a knowledge workspace.</p><Link href="/documents" className="button button-primary button-sm"><Plus size={15} /> Add a document</Link></div>}
        <Link href="/documents" className="panel-footer-link">Browse all documents <ArrowRight size={14} /></Link>
      </section>
      <section className="right-stack"><div className="panel quick-start-panel"><div className="panel-heading"><div><h2>Start with a question</h2><p>Try a prompt across your research</p></div><span className="sparkle-small"><Sparkles size={15} /></span></div><div className="suggestion-list">{prompts.map((prompt) => <Link href={`/chat?prompt=${encodeURIComponent(prompt)}`} key={prompt} className="suggestion-row"><span>{prompt}</span><ArrowUpRight size={15} /></Link>)}</div><Link href="/chat" className="button button-primary full-button"><MessageSquareText size={16} /> Open AI chat</Link></div>
      <div className="panel recent-chat-panel"><div className="panel-heading"><div><h2>Recent conversations</h2><p>Pick up where you left off</p></div><Link href="/history" className="icon-button" aria-label="View history"><ArrowRight size={16} /></Link></div>{recentChats.length ? <div className="conversation-preview-list">{recentChats.map((chat) => <Link href={`/chat/${chat.id}`} className="conversation-preview" key={chat.id}><span className="conversation-icon"><MessageSquareText size={16} /></span><span className="conversation-preview-copy"><b>{chat.title}</b><small>{chat.documentIds.length} source{chat.documentIds.length === 1 ? "" : "s"} · {formatDate(chat.updatedAt, { month: "short", day: "numeric" })}</small></span><ArrowRight size={14} /></Link>)}</div> : <div className="empty-mini">No conversations yet. <Link href="/chat">Start one</Link></div>}</div></section>
    </div>
    <div className="tip-banner"><div className="tip-icon"><Sparkles size={17} /></div><div><b>A clearer way to explore your research</b><p>Ask questions across multiple indexed documents and inspect the source passages behind each answer.</p></div><Link href="/chat" className="tip-link">Explore your sources <ArrowRight size={15} /></Link></div>
  </div>;
}

function StatCard({ title, value, note, icon, tone }: { title: string; value: number; note: string; icon: React.ReactNode; tone: string }) {
  return <div className="stat-card"><div className={`stat-icon stat-${tone}`}>{icon}</div><div className="stat-label">{title}</div><div className="stat-value">{value}<span className={`stat-trend ${value ? "trend-up" : ""}`}>{value ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}</span></div><div className="stat-note">{note}</div></div>;
}
