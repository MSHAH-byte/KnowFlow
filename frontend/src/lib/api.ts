import { mockApi } from "@/lib/mockApi";
import type { ChatRequest, ChatResponse, Conversation, DocumentStatus, KnowFlowDocument, UploadResult, WorkspaceSettings, WorkspaceStats } from "@/types/knowflow";

export interface UploadCallbacks {
  onStage: (status: DocumentStatus, progress: number) => void;
  signal?: AbortSignal;
}

export interface KnowFlowApi {
  listDocuments(): Promise<KnowFlowDocument[]>;
  getDocument(documentId: string): Promise<KnowFlowDocument | undefined>;
  uploadDocument(file: File, callbacks?: UploadCallbacks): Promise<UploadResult>;
  deleteDocument(documentId: string): Promise<void>;
  retryDocument(document: KnowFlowDocument, callbacks?: UploadCallbacks): Promise<KnowFlowDocument>;
  listConversations(): Promise<Conversation[]>;
  createConversation(documentIds: string[], scopeMode: Conversation["scopeMode"]): Promise<Conversation>;
  getConversation(conversationId: string): Promise<Conversation | undefined>;
  renameConversation(conversationId: string, title: string): Promise<void>;
  deleteConversation(conversationId: string): Promise<void>;
  sendChatMessage(request: ChatRequest, documents?: KnowFlowDocument[]): Promise<ChatResponse>;
  getWorkspaceStats(documents: KnowFlowDocument[], conversations: Conversation[]): Promise<WorkspaceStats>;
  getSettings(): Promise<WorkspaceSettings>;
  updateSettings(settings: WorkspaceSettings): Promise<WorkspaceSettings>;
}

const apiBase = process.env.NEXT_PUBLIC_API_URL;
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  if (!apiBase) throw new Error("Set NEXT_PUBLIC_API_URL before using the API adapter.");
  const response = await fetch(`${apiBase}${path}`, { ...init, headers: { ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }), ...init?.headers } });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(payload?.detail ?? `Request failed (${response.status}).`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

const httpApi: KnowFlowApi = {
  listDocuments: () => request("/api/v1/documents"),
  getDocument: (documentId) => request(`/api/v1/documents/${documentId}`),
  async uploadDocument(file) { const body = new FormData(); body.append("file", file); return request("/api/v1/documents/upload", { method: "POST", body }); },
  deleteDocument: (documentId) => request(`/api/v1/documents/${documentId}`, { method: "DELETE" }),
  async retryDocument(document) { const result = await request<UploadResult>(`/api/v1/documents/${document.id}/retry`, { method: "POST" }); return result.document; },
  listConversations: () => request("/api/v1/conversations"),
  createConversation: (documentIds, scopeMode) => request("/api/v1/conversations", { method: "POST", body: JSON.stringify({ documentIds, scopeMode }) }),
  getConversation: (conversationId) => request(`/api/v1/conversations/${conversationId}`),
  renameConversation: (conversationId, title) => request(`/api/v1/conversations/${conversationId}`, { method: "PATCH", body: JSON.stringify({ title }) }),
  deleteConversation: (conversationId) => request(`/api/v1/conversations/${conversationId}`, { method: "DELETE" }),
  sendChatMessage: (chatRequest) => request("/api/v1/chat", { method: "POST", body: JSON.stringify(chatRequest) }),
  getWorkspaceStats: (documents, conversations) => Promise.resolve({ totalDocuments: documents.filter((d) => d.status !== "deleted").length, indexedDocuments: documents.filter((d) => d.status === "indexed").length, processingDocuments: documents.filter((d) => !["indexed", "failed", "deleted"].includes(d.status)).length, conversations: conversations.length }),
  getSettings: () => request("/api/v1/settings"),
  updateSettings: (settings) => request("/api/v1/settings", { method: "PATCH", body: JSON.stringify(settings) }),
};

export const api: KnowFlowApi = process.env.NEXT_PUBLIC_USE_MOCK_API === "false" && apiBase ? httpApi : mockApi;
