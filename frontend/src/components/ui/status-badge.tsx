import type { DocumentStatus, EvidenceStatus } from "@/types/knowflow";

const labels: Record<DocumentStatus, string> = { waiting: "Waiting", uploading: "Uploading", extracting: "Extracting", chunking: "Chunking", embedding: "Embedding", indexing: "Indexing", indexed: "Indexed", failed: "Failed", deleted: "Deleted" };
export function StatusBadge({ status }: { status: DocumentStatus }) {
  return <span className={`status-badge status-${status}`}><i />{labels[status]}</span>;
}

export function EvidenceBadge({ status }: { status: EvidenceStatus }) {
  const label = status === "sufficient" ? "Strong evidence" : status === "partial" ? "Partial evidence" : "Insufficient evidence";
  return <span className={`evidence-badge evidence-${status}`}><i />{label}</span>;
}
