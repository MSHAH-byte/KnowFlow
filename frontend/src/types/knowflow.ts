export type DocumentStatus =
  | "waiting"
  | "uploading"
  | "extracting"
  | "chunking"
  | "embedding"
  | "indexing"
  | "indexed"
  | "failed"
  | "deleted";

export type EvidenceStatus = "sufficient" | "partial" | "insufficient";
export type ScopeMode = "all" | "selected" | "single";

export interface DocumentChunk {
  id: string;
  documentId: string;
  page: number;
  text: string;
}

export interface KnowFlowDocument {
  id: string;
  name: string;
  size: number;
  uploadedAt: string;
  pages: number;
  chunkCount: number;
  status: DocumentStatus;
  progress?: number;
  summary: string;
  color: string;
  error?: string;
}

export interface Citation {
  id: string;
  documentId: string;
  page: number;
  chunkId: string;
  passage: string;
  relevance: number;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: string;
  citations: Citation[];
  evidence?: EvidenceStatus;
  feedback?: "helpful" | "not-helpful";
}

export interface Conversation {
  id: string;
  title: string;
  documentIds: string[];
  scopeMode: ScopeMode;
  messages: Message[];
  createdAt: string;
  updatedAt: string;
}

export interface ChatRequest {
  conversationId: string;
  question: string;
  documentIds: string[];
  scopeMode: ScopeMode;
}

export interface ChatResponse {
  message: Message;
  conversationId: string;
}

export interface UploadResult {
  document: KnowFlowDocument;
  simulated: true;
}

export interface WorkspaceSettings {
  displayName: string;
  email: string;
  workspaceName: string;
  provider: "Ollama (local)" | "Groq (planned)";
  topK: number;
  defaultScope: ScopeMode;
}

export interface WorkspaceStats {
  totalDocuments: number;
  indexedDocuments: number;
  processingDocuments: number;
  conversations: number;
}

export interface ApiError {
  code: string;
  message: string;
}
