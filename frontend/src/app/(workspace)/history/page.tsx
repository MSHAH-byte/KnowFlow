"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowDownWideNarrow, ArrowRight, Clock3, FileText, MessageSquareText, Pencil, Search, Trash2, X } from "lucide-react";
import { useWorkspace } from "@/context/workspace-context";
import { Button } from "@/components/ui/button";
import { formatDate } from "@/lib/format";

export default function HistoryPage() {
  const { conversations, documents, loading, loadError, refreshWorkspace, renameConversation, deleteConversation } = useWorkspace();
  const [query, setQuery] = useState("");
  const [docFilter, setDocFilter] = useState("all");
  const [sort, setSort] = useState("recent");
  const [editing, setEditing] = useState<{ id: string; title: string } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const visible = useMemo(() => conversations.filter((conversation) => {
    const text = `${conversation.title} ${conversation.messages.map((message) => message.content).join(" ")}`.toLowerCase();
    return text.includes(query.toLowerCase()) && (docFilter === "all" || conversation.documentIds.includes(docFilter));
  }).sort((a, b) => sort === "oldest" ? a.updatedAt.localeCompare(b.updatedAt) : a.updatedAt.localeCompare(b.updatedAt) * -1), [conversations, query, docFilter, sort]);
  const confirmDelete = async (id: string) => {
    if (!window.confirm("Delete this conversation? Its messages and citation references will be removed.")) return;
    setActionError(null);
    try { await deleteConversation(id); }
    catch (error) { setActionError(error instanceof Error ? error.message : "Could not delete the conversation."); }
  };
  const saveTitle = async () => {
    if (!editing || saving) return;
    setSaving(true);
    setActionError(null);
    try {
      await renameConversation(editing.id, editing.title.trim() || "Untitled research");
      setEditing(null);
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Could not rename the conversation.");
    } finally { setSaving(false); }
  };
  return <div className="page-stack">
    <div className="page-heading-row"><div><span className="eyebrow">YOUR RESEARCH TRAIL</span><h1>Conversation history</h1><p>Return to an earlier question, source, or line of thinking.</p></div><Link href="/chat" className="button button-primary"><MessageSquareText size={16} /> New conversation</Link></div>
    <div className="history-summary"><div className="history-sum-icon"><Clock3 size={18} /></div><div><b>{conversations.length} research conversations</b><small>Private to your workspace · saved automatically</small></div><div className="history-sum-total"><b>{conversations.reduce((sum, conversation) => sum + conversation.messages.length, 0)}</b><small>total messages</small></div></div>
    <section className="panel history-panel"><div className="library-toolbar"><div className="search-wrap"><Search size={16} /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search conversations..." aria-label="Search conversation history" />{query && <button className="search-clear" onClick={() => setQuery("")} aria-label="Clear search"><X size={14} /></button>}</div><div className="toolbar-right"><label className="history-select"><FileText size={15} /><select value={docFilter} onChange={(e) => setDocFilter(e.target.value)} aria-label="Filter by document"><option value="all">All documents</option>{documents.filter((doc) => doc.status !== "deleted").map((doc) => <option value={doc.id} key={doc.id}>{doc.name}</option>)}</select></label><label className="sort-select"><ArrowDownWideNarrow size={15} /><select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort history"><option value="recent">Most recent</option><option value="oldest">Oldest first</option></select></label></div></div>
      {(loadError || actionError) && <div className="error-callout" role="alert">{actionError ?? loadError}<Button size="sm" onClick={() => { setActionError(null); void refreshWorkspace(); }}>Retry</Button></div>}
      {loading ? <div className="workspace-loading" role="status">Loading conversation history…</div> : visible.length > 0 ? <div className="history-list">{visible.map((conversation) => {
        const sources = conversation.documentIds.map((id) => documents.find((doc) => doc.id === id)?.name ?? "Removed document");
        const lastMessage = [...conversation.messages].reverse().find((message) => message.role === "assistant") ?? conversation.messages.at(-1);
        return <article className="history-item" key={conversation.id}><Link href={`/chat/${conversation.id}`} className="history-item-main"><span className="history-chat-icon"><MessageSquareText size={17} /></span><span className="history-copy"><span className="history-title-line"><b>{conversation.title}</b><small>{formatDate(conversation.updatedAt, { month: "short", day: "numeric", year: "numeric" })}</small></span><span className="history-preview">{lastMessage?.content.replace(/\*|\[|\]/g, "").slice(0, 170) || "No messages yet — open this conversation to continue."}</span><span className="history-source-list">{sources.slice(0, 2).map((source, i) => <span key={`${source}-${i}`}><FileText size={12} />{source}</span>)}{sources.length > 2 && <i>+{sources.length - 2} more</i>}</span></span><span className="history-message-count">{conversation.messages.length} messages</span><ArrowRight size={16} className="history-arrow" /></Link><div className="history-item-actions"><button className="icon-button" aria-label={`Rename ${conversation.title}`} onClick={() => setEditing({ id: conversation.id, title: conversation.title })}><Pencil size={14} /></button><button className="icon-button danger-hover" aria-label={`Delete ${conversation.title}`} onClick={() => confirmDelete(conversation.id)}><Trash2 size={15} /></button></div></article>;
      })}</div> : !loadError ? <div className="empty-state history-empty"><div className="empty-icon"><MessageSquareText size={22} /></div><b>{query || docFilter !== "all" ? "No matching conversations" : "Your research starts here"}</b><p>{query || docFilter !== "all" ? "Try changing your search or document filter." : "Start a research chat and your conversation will appear here."}</p>{!query && docFilter === "all" && <Link href="/chat" className="button button-primary button-sm"><MessageSquareText size={15} /> Start a conversation</Link>}</div> : null}
      <div className="table-footer"><span>Showing {visible.length} of {conversations.length} conversations</span><span>Citations remain in history if a document is removed</span></div>
    </section>
    {editing && <div className="modal-scrim"><section className="modal rename-modal" role="dialog" aria-modal="true" aria-labelledby="rename-title"><div className="modal-head"><div><span className="eyebrow">CONVERSATION</span><h2 id="rename-title">Rename conversation</h2><p>Give this research thread a clear title.</p></div><button className="icon-button" aria-label="Close rename dialog" onClick={() => setEditing(null)}><X size={18} /></button></div><label className="field-label">Title<input autoFocus value={editing.title} maxLength={80} onChange={(e) => setEditing({ ...editing, title: e.target.value })} onKeyDown={(e) => { if (e.key === "Enter") void saveTitle(); }} /></label><div className="modal-actions"><Button disabled={saving} onClick={() => setEditing(null)}>Cancel</Button><Button disabled={saving} variant="primary" onClick={() => void saveTitle()}>{saving ? "Saving…" : "Save title"}</Button></div></section></div>}
  </div>;
}
