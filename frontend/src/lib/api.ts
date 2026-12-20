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
export const usesHttpApi = process.env.NEXT_PUBLIC_USE_MOCK_API === "false" && Boolean(apiBase);

export interface OwnerSession {
  email: string;
}

function normalizeDocument(value: Record<string, unknown>): KnowFlowDocument {
  return {
    id: String(value.id),
    name: String(value.name),
    size: Number(value.size),
    uploadedAt: String(value.uploadedAt ?? value.uploaded_at),
    pages: Number(value.pages),
    chunkCount: Number(value.chunkCount ?? value.chunk_count),
    status: value.status as DocumentStatus,
    progress: value.progress as number | undefined,
    summary: String(value.summary ?? ""),
    color: String(value.color ?? "indigo"),
    error: value.error as string | undefined,
  };
}

function normalizeSettings(value: Record<string, unknown>): WorkspaceSettings {
  return {
    displayName: String(value.displayName ?? value.display_name),
    email: String(value.email),
    workspaceName: String(value.workspaceName ?? value.workspace_name),
    provider: String(value.provider),
    topK: Number(value.topK ?? value.top_k),
    defaultScope: value.defaultScope as WorkspaceSettings["defaultScope"] ??
      value.default_scope as WorkspaceSettings["defaultScope"],
  };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  if (!apiBase) throw new Error("Set NEXT_PUBLIC_API_URL before using the API adapter.");
  const response = await fetch(`${apiBase}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...init?.headers,
    },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    const isAuthAction =
      path === "/api/v1/auth/login" || path === "/api/v1/auth/logout";
    if (
      response.status === 401 &&
      !isAuthAction &&
      typeof window !== "undefined" &&
      window.location.pathname !== "/login"
    ) {
      window.location.assign("/login");
    }
    throw new Error(payload?.detail ?? `Request failed (${response.status}).`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function getOwnerSession(): Promise<OwnerSession> {
  return request<OwnerSession>("/api/v1/auth/session");
}

export function registerUser(email: string, password: string): Promise<OwnerSession> {
  return request<OwnerSession>("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function loginOwner(email: string, password: string): Promise<OwnerSession> {
  return request<OwnerSession>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function logoutOwner(): Promise<void> {
  return request<void>("/api/v1/auth/logout", { method: "POST" });
}

const httpApi: KnowFlowApi = {
  async listDocuments() {
    const documents = await request<Record<string, unknown>[]>("/api/v1/documents");
    return documents.map(normalizeDocument);
  },
  async getDocument(documentId) {
    const document = await request<Record<string, unknown> | null>(`/api/v1/documents/${documentId}`);
    return document ? normalizeDocument(document) : undefined;
  },
  async uploadDocument(file, callbacks) {
    const body = new FormData();
    body.append("file", file);
    callbacks?.onStage("uploading", 10);
    const result = await request<{ document: Record<string, unknown>; simulated: boolean }>(
      "/api/v1/documents/upload",
      { method: "POST", body, signal: callbacks?.signal },
    );
    const document = normalizeDocument(result.document);
    callbacks?.onStage(document.status, document.progress ?? 100);
    return { document, simulated: result.simulated };
  },
  deleteDocument: (documentId) => request(`/api/v1/documents/${documentId}`, { method: "DELETE" }),
  async retryDocument(document, callbacks) {
    callbacks?.onStage("uploading", 10);
    const result = await request<{ document: Record<string, unknown>; simulated: boolean }>(
      `/api/v1/documents/${document.id}/retry`,
      { method: "POST", signal: callbacks?.signal },
    );
    const retriedDocument = normalizeDocument(result.document);
    callbacks?.onStage(retriedDocument.status, retriedDocument.progress ?? 100);
    return retriedDocument;
  },
  listConversations: () => request("/api/v1/conversations"),
  createConversation: (documentIds, scopeMode) => request("/api/v1/conversations", { method: "POST", body: JSON.stringify({ documentIds, scopeMode }) }),
  getConversation: (conversationId) => request(`/api/v1/conversations/${conversationId}`),
  renameConversation: (conversationId, title) => request(`/api/v1/conversations/${conversationId}`, { method: "PATCH", body: JSON.stringify({ title }) }),
  deleteConversation: (conversationId) => request(`/api/v1/conversations/${conversationId}`, { method: "DELETE" }),
  sendChatMessage: (chatRequest) => request("/api/v1/chat", { method: "POST", body: JSON.stringify(chatRequest) }),
  getWorkspaceStats: (documents, conversations) => Promise.resolve({ totalDocuments: documents.filter((d) => d.status !== "deleted").length, indexedDocuments: documents.filter((d) => d.status === "indexed").length, processingDocuments: documents.filter((d) => !["indexed", "failed", "deleted"].includes(d.status)).length, conversations: conversations.length }),
  async getSettings() {
    return normalizeSettings(await request<Record<string, unknown>>("/api/v1/settings"));
  },
  async updateSettings(settings) {
    const value = await request<Record<string, unknown>>("/api/v1/settings", {
      method: "PATCH",
      body: JSON.stringify({
        display_name: settings.displayName,
        email: settings.email,
        workspace_name: settings.workspaceName,
        provider: settings.provider,
        top_k: settings.topK,
        default_scope: settings.defaultScope,
      }),
    });
    return normalizeSettings(value);
  },
};

export const api: KnowFlowApi = usesHttpApi ? httpApi : mockApi;
