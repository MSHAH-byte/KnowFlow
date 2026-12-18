"use client";

import { useRef, useState } from "react";
import { FileUp, LoaderCircle, X } from "lucide-react";
import { useWorkspace } from "@/context/workspace-context";
import { formatBytes } from "@/lib/format";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { usesHttpApi } from "@/lib/api";

export function UploadDialog({ onClose }: { onClose: () => void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [selected, setSelected] = useState<File[]>([]);
  const [running, setRunning] = useState(false);
  const [notice, setNotice] = useState("");
  const { documents, addFiles, cancelDocument } = useWorkspace();

  const choose = (files: FileList | null) => {
    if (!files) return;
    setSelected((existing) => [...existing, ...Array.from(files).filter((file) => !existing.some((item) => item.name === file.name))]);
    setNotice("");
  };
  const start = async () => {
    if (!selected.length) return;
    setRunning(true);
    try {
      const result = await addFiles(selected);
      setNotice(result.skipped.length
        ? `Added ${result.added}. Skipped: ${result.skipped.join(", ")}`
        : `${result.added} file${result.added === 1 ? "" : "s"} ${usesHttpApi ? "uploaded" : "added to the demo queue"}.`);
      if (result.added) setSelected([]);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "The files could not be uploaded.");
    } finally {
      setRunning(false);
    }
  };
  const busyDocs = documents.filter((item) => ["waiting", "uploading", "extracting", "chunking", "embedding", "indexing"].includes(item.status));

  return <div className="modal-scrim" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !running) onClose(); }}>
    <section className="modal upload-modal" role="dialog" aria-modal="true" aria-labelledby="upload-title">
      <div className="modal-head"><div><span className="eyebrow">DOCUMENT LIBRARY</span><h2 id="upload-title">Add documents</h2><p>Bring your research together in one workspace.</p></div><button className="icon-button" aria-label="Close upload dialog" disabled={running} onClick={onClose}><X size={18} /></button></div>
      <div className={`dropzone ${dragging ? "dropzone-active" : ""}`} onDragEnter={(event) => { event.preventDefault(); setDragging(true); }} onDragOver={(event) => event.preventDefault()} onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node)) setDragging(false); }} onDrop={(event) => { event.preventDefault(); setDragging(false); choose(event.dataTransfer.files); }}>
        <input ref={inputRef} type="file" accept="application/pdf,.pdf" multiple hidden onChange={(event) => choose(event.target.files)} />
        <div className="upload-icon"><FileUp size={22} /></div><b>Drop your PDFs here</b><span>or <button className="inline-link" onClick={() => inputRef.current?.click()}>browse files</button> from your computer</span><small>PDF only · up to 25 MB per file · multiple files supported</small>
      </div>
      {selected.length > 0 && <div className="selected-files"><div className="section-label">READY TO ADD <span>{selected.length}</span></div>{selected.map((file, index) => <div className="selected-file" key={`${file.name}-${index}`}><span className="file-icon">PDF</span><span className="selected-file-name"><b>{file.name}</b><small>{formatBytes(file.size)}</small></span><button className="icon-button" aria-label={`Remove ${file.name}`} onClick={() => setSelected((items) => items.filter((_, i) => i !== index))}><X size={15} /></button></div>)}</div>}
      {busyDocs.length > 0 && <div className="selected-files"><div className="section-label">{usesHttpApi ? "PROCESSING DOCUMENTS" : "PROCESSING IN THIS DEMO"} <span>{busyDocs.length}</span></div>{busyDocs.slice(0, 4).map((doc) => <div className="queue-row" key={doc.id}><span className="queue-name">{doc.name}</span><div className="progress-track"><i style={{ width: `${doc.progress ?? 0}%` }} /></div><span className="queue-progress">{doc.progress ?? 0}%</span><StatusBadge status={doc.status} /><button className="icon-button action-icon" title="Cancel processing" aria-label={`Cancel processing for ${doc.name}`} onClick={() => cancelDocument(doc.id)}><X size={14} /></button></div>)}</div>}
      {notice && <div className="notice-box" role="status">{notice}</div>}
      <div className="demo-note"><span className="demo-note-dot" /><span>{usesHttpApi ? <><b>Private document upload</b> PDFs are uploaded to your workspace and indexed for grounded chat.</> : <><b>Demo mode</b> Files are not uploaded to a server. Processing is simulated in this browser.</>}</span></div>
      <div className="modal-actions"><Button disabled={running} onClick={onClose}>Close</Button><Button variant="primary" disabled={!selected.length || running} onClick={() => void start()} icon={running ? <LoaderCircle className="spin" size={16} /> : <FileUp size={16} />}>{running ? "Processing files…" : `Add ${selected.length || ""} document${selected.length === 1 ? "" : "s"}`}</Button></div>
    </section>
  </div>;
}
