"use client";

import { useState } from "react";
import { Check, Database, FileText, RotateCcw, Settings2, SlidersHorizontal, UserRound, X } from "lucide-react";
import { useWorkspace } from "@/context/workspace-context";
import { Button } from "@/components/ui/button";
import { usesHttpApi } from "@/lib/api";
import type { ScopeMode, WorkspaceSettings } from "@/types/knowflow";

export default function SettingsPage() {
  const { settings, setSettings, resetWorkspace } = useWorkspace();
  const [draftPatch, setDraftPatch] = useState<Partial<WorkspaceSettings>>({});
  const draftSettings = { ...settings, ...draftPatch };
  const [saved, setSaved] = useState(false);
  const [confirm, setConfirm] = useState<"all" | "documents" | "conversations" | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const update = (patch: Partial<WorkspaceSettings>) => {
    setDraftPatch((current) => ({ ...current, ...patch }));
    setSaved(false);
  };
  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await setSettings(draftSettings);
      setDraftPatch({});
      setSaved(true);
      window.setTimeout(() => setSaved(false), 1800);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Settings could not be saved.");
    } finally { setSaving(false); }
  };
  const act = () => { if (confirm) { resetWorkspace(confirm); setConfirm(null); } };
  return <div className="page-stack settings-page">
    <div className="page-heading-row"><div><span className="eyebrow">WORKSPACE PREFERENCES</span><h1>Settings</h1><p>Manage your workspace profile and research preferences.</p></div><div>{saved && <span className="saved-indicator"><Check size={14} /> {usesHttpApi ? "Saved to workspace" : "Saved in this browser"}</span>}<Button variant="primary" disabled={saving} onClick={() => void save()}>{saving ? "Saving…" : "Save changes"}</Button></div></div>
    {error && <div className="error-callout" role="alert">{error}</div>}
    <div className="settings-layout"><nav className="settings-nav"><a href="#profile" className="settings-nav-active"><UserRound size={16} /> Profile</a><a href="#rag"><SlidersHorizontal size={16} /> Research settings</a><a href="#models"><Database size={16} /> Models</a><a href="#danger"><RotateCcw size={16} /> Data & reset</a></nav><div className="settings-content">
      <section className="panel settings-panel" id="profile"><div className="settings-panel-heading"><span className="settings-panel-icon"><UserRound size={17} /></span><div><h2>Profile & workspace</h2><p>Your personal details and current workspace.</p></div></div><div className="settings-fields"><label className="field-label">Display name<input value={draftSettings.displayName} disabled={saving} onChange={(e) => update({ displayName: e.target.value })} /></label><label className="field-label">Email address<input value={draftSettings.email} disabled={saving} onChange={(e) => update({ email: e.target.value })} type="email" /></label><label className="field-label">Workspace name<input value={draftSettings.workspaceName} disabled={saving} onChange={(e) => update({ workspaceName: e.target.value })} /></label></div><div className="settings-footnote"><span className="demo-note-dot" /> {usesHttpApi ? "Profile details are saved to your workspace." : "Profile details are stored locally for this demo."}</div></section>
      <section className="panel settings-panel" id="rag"><div className="settings-panel-heading"><span className="settings-panel-icon"><Settings2 size={17} /></span><div><h2>Research preferences</h2><p>Adjust the defaults used when exploring your documents.</p></div></div><div className="settings-options"><label className="field-label">Default document scope<select value={draftSettings.defaultScope} disabled={saving} onChange={(e) => update({ defaultScope: e.target.value as ScopeMode })}><option value="all">All indexed documents</option><option value="selected">Choose documents each time</option><option value="single">Single document</option></select><small>Preselects a scope when you start a new chat.</small></label><label className="field-label">Retrieval top-k<select value={draftSettings.topK} disabled={saving} onChange={(e) => update({ topK: Number(e.target.value) })}><option value={5}>5 chunks</option><option value={10}>10 chunks</option><option value={15}>15 chunks</option><option value={20}>20 chunks</option></select><small>{usesHttpApi ? "Controls the number of candidate passages considered for retrieval." : "Number of relevant passages considered in the mock configuration."}</small></label></div></section>
      <section className="panel settings-panel" id="models"><div className="settings-panel-heading"><span className="settings-panel-icon"><Database size={17} /></span><div><h2>Models & providers</h2><p>{usesHttpApi ? "Provider preference saved in your workspace." : "Configuration preview only. This demo does not call any model provider."}</p></div>{!usesHttpApi && <span className="mock-tag">MOCK</span>}</div><label className="field-label provider-field">Language model provider<select value={draftSettings.provider} disabled={saving} onChange={(e) => update({ provider: e.target.value })}>{usesHttpApi ? <option>Groq</option> : <><option>Groq</option><option>Ollama (local)</option></>}</select></label><div className="model-info-grid"><div><span>EMBEDDING MODEL</span><b>gemini-embedding-001</b><small>Google Gemini · API</small></div><div><span>RETRIEVAL</span><b>Vector similarity</b><small>ChromaDB · cosine</small></div><div><span>ANSWER MODEL</span><b>{draftSettings.provider}</b><small>{usesHttpApi ? "Groq · production" : "Groq or Ollama · local preview"}</small></div></div><div className="settings-footnote"><span className="demo-note-dot" /> {usesHttpApi ? "Production pipeline: Gemini embeddings, ChromaDB vector similarity, and Groq for answers." : "Preview only; local backend Ollama is used when OLLAMA_ENABLED=true."}</div></section>
      <section className="panel settings-panel appearance-panel"><div className="settings-panel-heading"><span className="settings-panel-icon"><FileText size={17} /></span><div><h2>Appearance</h2><p>Choose how KnowFlow looks in your workspace.</p></div></div><div className="appearance-choice"><div className="appearance-preview light-preview"><span /><span /><span /></div><div><b>Light</b><small>Clean, bright, and ready for reading</small></div><span className="selected-check"><Check size={14} /></span></div><div className="coming-choice"><b>More themes</b><span>Coming soon</span></div></section>
      <section className="panel danger-panel" id="danger"><div className="danger-heading"><span className="danger-icon"><RotateCcw size={17} /></span><div><h2>Reset demo data</h2><p>Remove mock data from this browser. This will not affect your local PDF files.</p></div></div><div className="danger-actions"><div><b>Reset workspace</b><small>Restore sample documents and conversations.</small></div><Button variant="danger" size="sm" onClick={() => setConfirm("all")}>Reset workspace</Button></div><div className="danger-actions"><div><b>Clear conversations</b><small>Remove all saved chat history and citations.</small></div><Button size="sm" onClick={() => setConfirm("conversations")}>Clear history</Button></div><div className="danger-actions"><div><b>Remove mock documents</b><small>Clear the document library from this browser.</small></div><Button size="sm" onClick={() => setConfirm("documents")}>Remove documents</Button></div></section>
    </div></div>
    {confirm && <div className="modal-scrim"><section className="modal confirm-modal" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title"><button className="icon-button confirm-close" aria-label="Close" onClick={() => setConfirm(null)}><X size={18} /></button><div className="confirm-warning-icon"><RotateCcw size={19} /></div><h2 id="confirm-title">{confirm === "all" ? "Reset this workspace?" : confirm === "documents" ? "Remove all documents?" : "Clear conversation history?"}</h2><p>{confirm === "all" ? "Your local demo data will be restored to the original sample workspace." : confirm === "documents" ? "The mock library will be cleared. Conversation citations remain as historical references." : "All conversations, messages, and their citation references will be removed."}</p><div className="modal-actions"><Button onClick={() => setConfirm(null)}>Cancel</Button><Button variant="danger" onClick={act}>{confirm === "all" ? "Reset workspace" : "Confirm"}</Button></div></section></div>}
  </div>;
}
