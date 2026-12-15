"use client";

import { createContext, useContext, useEffect, useMemo, useReducer, useRef, useSyncExternalStore, type ReactNode } from "react";
import { api } from "@/lib/api";
import { seedConversations, seedDocuments, seedSettings } from "@/data/seed";
import type { ChatRequest, Conversation, KnowFlowDocument, Message, ScopeMode, WorkspaceSettings } from "@/types/knowflow";

interface WorkspaceState {
  documents: KnowFlowDocument[];
  conversations: Conversation[];
  settings: WorkspaceSettings;
}

type Action =
  | { type: "hydrate"; state: WorkspaceState }
  | { type: "document-upsert"; document: KnowFlowDocument }
  | { type: "document-delete"; id: string }
  | { type: "conversation-upsert"; conversation: Conversation }
  | { type: "conversation-delete"; id: string }
  | { type: "message-add"; conversationId: string; message: Message }
  | { type: "settings"; settings: WorkspaceSettings }
  | { type: "reset"; conversationsOnly?: boolean; documentsOnly?: boolean };

const initialState: WorkspaceState = { documents: seedDocuments, conversations: seedConversations, settings: seedSettings };
function reducer(state: WorkspaceState, action: Action): WorkspaceState {
  switch (action.type) {
    case "hydrate": return action.state;
    case "document-upsert": return { ...state, documents: [action.document, ...state.documents.filter((item) => item.id !== action.document.id)] };
    case "document-delete": return { ...state, documents: state.documents.filter((item) => item.id !== action.id) };
    case "conversation-upsert": return { ...state, conversations: [action.conversation, ...state.conversations.filter((item) => item.id !== action.conversation.id)] };
    case "conversation-delete": return { ...state, conversations: state.conversations.filter((item) => item.id !== action.id) };
    case "message-add": return { ...state, conversations: state.conversations.map((item) => item.id === action.conversationId ? { ...item, title: item.messages.length === 0 && action.message.role === "user" ? action.message.content.slice(0, 46) : item.title, messages: [...item.messages, action.message], updatedAt: new Date().toISOString() } : item) };
    case "settings": return { ...state, settings: action.settings };
    case "reset": return action.conversationsOnly ? { ...state, conversations: [] } : action.documentsOnly ? { ...state, documents: [] } : initialState;
  }
}

interface WorkspaceContextValue extends WorkspaceState {
  hydrated: boolean;
  addFiles(files: File[]): Promise<{ added: number; skipped: string[] }>;
  retryDocument(id: string): Promise<void>;
  cancelDocument(id: string): void;
  deleteDocuments(ids: string[]): Promise<void>;
  createConversation(documentIds: string[], scopeMode: ScopeMode): Promise<Conversation>;
  submitMessage(conversationId: string, question: string, documentIds: string[], scopeMode: ScopeMode): Promise<void>;
  retryAnswer(conversationId: string, question: string, documentIds: string[], scopeMode: ScopeMode): Promise<void>;
  renameConversation(id: string, title: string): void;
  deleteConversation(id: string): void;
  setSettings(settings: WorkspaceSettings): void;
  resetWorkspace(mode?: "all" | "documents" | "conversations"): void;
  setFeedback(conversationId: string, messageId: string, feedback: Message["feedback"]): void;
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);
const STORAGE_KEY = "knowflow-workspace-v1";
const newId = (prefix: string) => `${prefix}-${crypto.randomUUID()}`;
const subscribeHydration = () => () => {};
const getHydrated = () => true;
const getServerHydrated = () => false;

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const uploadControllers = useRef(new Map<string, AbortController>());
  const hydrated = useSyncExternalStore(subscribeHydration, getHydrated, getServerHydrated);

  useEffect(() => {
    try {
      if (process.env.NEXT_PUBLIC_USE_MOCK_API === "false" && process.env.NEXT_PUBLIC_API_URL) {
        void Promise.all([api.listDocuments(), api.listConversations(), api.getSettings()]).then(([documents, conversations, settings]) => dispatch({ type: "hydrate", state: { documents, conversations, settings } })).catch(() => undefined);
      } else {
        const saved = localStorage.getItem(STORAGE_KEY);
        if (saved) {
          const parsed = JSON.parse(saved) as Partial<WorkspaceState>;
          dispatch({ type: "hydrate", state: { documents: parsed.documents ?? seedDocuments, conversations: parsed.conversations ?? seedConversations, settings: parsed.settings ?? seedSettings } });
        }
      }
    } catch {
      localStorage.removeItem(STORAGE_KEY);
    }
  }, []);

  useEffect(() => {
    if (hydrated) localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  }, [hydrated, state]);

  const value = useMemo<WorkspaceContextValue>(() => ({
    ...state,
    hydrated,
    async addFiles(files) {
      const seen = new Set(state.documents.map((item) => item.name.toLowerCase()));
      const skipped: string[] = [];
      const jobs = files.map(async (file) => {
        if (seen.has(file.name.toLowerCase())) { skipped.push(`${file.name} (duplicate)`); return; }
        seen.add(file.name.toLowerCase());
        if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") { skipped.push(`${file.name} (not a PDF)`); return; }
        if (file.size > 25 * 1024 * 1024) { skipped.push(`${file.name} (over 25 MB)`); return; }
        const id = newId("doc");
        const doc: KnowFlowDocument = { id, name: file.name, size: file.size, uploadedAt: new Date().toISOString(), pages: Math.max(1, Math.round(file.size / 72000)), chunkCount: 0, status: "waiting", progress: 0, summary: "A PDF in the simulated processing queue.", color: "indigo" };
        const controller = new AbortController();
        uploadControllers.current.set(id, controller);
        dispatch({ type: "document-upsert", document: doc });
        try {
          const result = await api.uploadDocument(file, { signal: controller.signal, onStage(status, progress) { dispatch({ type: "document-upsert", document: { ...doc, status, progress } }); } });
          dispatch({ type: "document-upsert", document: { ...result.document, id, progress: 100 } });
        } catch (error) {
          if (controller.signal.reason !== "workspace-reset" && controller.signal.reason !== "document-deleted") dispatch({ type: "document-upsert", document: { ...doc, status: "failed", progress: 100, error: error instanceof Error ? error.message : "Upload could not be simulated." } });
        } finally { uploadControllers.current.delete(id); }
      });
      await Promise.all(jobs);
      return { added: files.length - skipped.length, skipped };
    },
    async retryDocument(id) {
      const document = state.documents.find((item) => item.id === id);
      if (!document) return;
      dispatch({ type: "document-upsert", document: { ...document, status: "waiting", progress: 0, error: undefined } });
      const controller = new AbortController();
      uploadControllers.current.set(id, controller);
      try {
        const result = await api.retryDocument(document, { signal: controller.signal, onStage(status, progress) { dispatch({ type: "document-upsert", document: { ...document, status, progress, error: undefined } }); } });
        dispatch({ type: "document-upsert", document: { ...result, progress: 100 } });
      } catch (error) {
        if (controller.signal.reason !== "workspace-reset" && controller.signal.reason !== "document-deleted") dispatch({ type: "document-upsert", document: { ...document, status: "failed", error: error instanceof Error ? error.message : "Retry failed." } });
      } finally { uploadControllers.current.delete(id); }
    },
    cancelDocument(id) {
      const controller = uploadControllers.current.get(id);
      if (controller) { controller.abort(); return; }
      const document = state.documents.find((item) => item.id === id);
      if (document && !["indexed", "failed", "deleted"].includes(document.status)) dispatch({ type: "document-upsert", document: { ...document, status: "failed", progress: 100, error: "Processing was cancelled." } });
    },
    async deleteDocuments(ids) {
      ids.forEach((id) => uploadControllers.current.get(id)?.abort("document-deleted"));
      await Promise.all(ids.map((id) => api.deleteDocument(id)));
      ids.forEach((id) => dispatch({ type: "document-delete", id }));
    },
    async createConversation(documentIds, scopeMode) {
      const conversation = await api.createConversation(documentIds, scopeMode);
      dispatch({ type: "conversation-upsert", conversation });
      return conversation;
    },
    async submitMessage(conversationId, question, documentIds, scopeMode) {
      const currentConversation = state.conversations.find((item) => item.id === conversationId);
      if (currentConversation) dispatch({ type: "conversation-upsert", conversation: { ...currentConversation, documentIds, scopeMode } });
      const userMessage: Message = { id: newId("msg"), role: "user", content: question, createdAt: new Date().toISOString(), citations: [] };
      dispatch({ type: "message-add", conversationId, message: userMessage });
      const request: ChatRequest = { conversationId, question, documentIds, scopeMode };
      try {
        const response = await api.sendChatMessage(request, state.documents);
        dispatch({ type: "message-add", conversationId, message: response.message });
        const conversation = state.conversations.find((item) => item.id === conversationId);
        if (conversation && conversation.title === "New research") dispatch({ type: "conversation-upsert", conversation: { ...conversation, title: question.slice(0, 46) || "New research", updatedAt: new Date().toISOString() } });
      } catch {
        dispatch({ type: "message-add", conversationId, message: { id: newId("msg"), role: "assistant", content: "The demo could not prepare a response. Please try again.", createdAt: new Date().toISOString(), citations: [], evidence: "insufficient" } });
      }
    },
    async retryAnswer(conversationId, question, documentIds, scopeMode) {
      try {
        const response = await api.sendChatMessage({ conversationId, question, documentIds, scopeMode }, state.documents);
        dispatch({ type: "message-add", conversationId, message: response.message });
      } catch {
        dispatch({ type: "message-add", conversationId, message: { id: newId("msg"), role: "assistant", content: "The demo could not prepare a new response. Please try again.", createdAt: new Date().toISOString(), citations: [], evidence: "insufficient" } });
      }
    },
    renameConversation(id, title) {
      const current = state.conversations.find((item) => item.id === id);
      if (!current) return;
      void api.renameConversation(id, title);
      dispatch({ type: "conversation-upsert", conversation: { ...current, title, updatedAt: new Date().toISOString() } });
    },
    deleteConversation(id) { void api.deleteConversation(id); dispatch({ type: "conversation-delete", id }); },
    setSettings(settings) { dispatch({ type: "settings", settings }); void api.updateSettings(settings); },
    resetWorkspace(mode) {
      if (mode !== "conversations") {
        uploadControllers.current.forEach((controller) => controller.abort("workspace-reset"));
        uploadControllers.current.clear();
      }
      dispatch({ type: "reset", conversationsOnly: mode === "conversations", documentsOnly: mode === "documents" });
    },
    setFeedback(conversationId, messageId, feedback) {
      const conversation = state.conversations.find((item) => item.id === conversationId);
      if (!conversation) return;
      dispatch({ type: "conversation-upsert", conversation: { ...conversation, messages: conversation.messages.map((message) => message.id === messageId ? { ...message, feedback } : message) } });
    },
  }), [state, hydrated]);

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace() {
  const context = useContext(WorkspaceContext);
  if (!context) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return context;
}
