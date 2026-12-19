"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { api, getOwnerSession, usesHttpApi } from "@/lib/api";
import { seedConversations, seedDocuments, seedSettings } from "@/data/seed";
import type {
  ChatRequest,
  Conversation,
  KnowFlowDocument,
  Message,
  ScopeMode,
  WorkspaceSettings,
} from "@/types/knowflow";

interface WorkspaceState {
  documents: KnowFlowDocument[];
  conversations: Conversation[];
  settings: WorkspaceSettings;
}

export type ChatSubmissionResult =
  | { status: "sent"; idempotencyKey: string; warning?: string }
  | { status: "failed"; idempotencyKey: string; error: string };

type Action =
  | { type: "hydrate"; state: WorkspaceState }
  | { type: "document-upsert"; document: KnowFlowDocument }
  | { type: "document-delete"; id: string }
  | { type: "conversation-upsert"; conversation: Conversation }
  | { type: "conversation-title"; id: string; title: string }
  | { type: "conversation-delete"; id: string }
  | { type: "message-add"; conversationId: string; message: Message }
  | { type: "message-failed"; conversationId: string; idempotencyKey: string; error?: string }
  | { type: "settings"; settings: WorkspaceSettings }
  | { type: "reset"; conversationsOnly?: boolean; documentsOnly?: boolean };

const initialState: WorkspaceState = {
  documents: seedDocuments,
  conversations: seedConversations,
  settings: seedSettings,
};
const emptyState: WorkspaceState = {
  documents: [],
  conversations: [],
  settings: seedSettings,
};
const storageKey = "knowflow-workspace-v1";
const newId = (prefix: string) => `${prefix}-${crypto.randomUUID()}`;
const getErrorMessage = (error: unknown, fallback: string) =>
  error instanceof Error ? error.message : fallback;

function reducer(state: WorkspaceState, action: Action): WorkspaceState {
  switch (action.type) {
    case "hydrate":
      return action.state;
    case "document-upsert":
      return {
        ...state,
        documents: [
          action.document,
          ...state.documents.filter((item) => item.id !== action.document.id),
        ],
      };
    case "document-delete":
      return {
        ...state,
        documents: state.documents.filter((item) => item.id !== action.id),
      };
    case "conversation-upsert":
      return {
        ...state,
        conversations: [
          action.conversation,
          ...state.conversations.filter((item) => item.id !== action.conversation.id),
        ],
      };
    case "conversation-title":
      return {
        ...state,
        conversations: state.conversations.map((conversation) =>
          conversation.id === action.id
            ? {
                ...conversation,
                title: action.title,
                updatedAt: new Date().toISOString(),
              }
            : conversation,
        ),
      };
    case "conversation-delete":
      return {
        ...state,
        conversations: state.conversations.filter((item) => item.id !== action.id),
      };
    case "message-add":
      return {
        ...state,
        conversations: state.conversations.map((conversation) =>
          conversation.id === action.conversationId
            ? {
                ...conversation,
                title:
                  conversation.messages.length === 0 && action.message.role === "user"
                    ? action.message.content.slice(0, 46)
                    : conversation.title,
                messages: [...conversation.messages, action.message],
                updatedAt: new Date().toISOString(),
              }
            : conversation,
        ),
      };
    case "message-failed":
      return {
        ...state,
        conversations: state.conversations.map((conversation) =>
            conversation.id === action.conversationId
              ? {
                  ...conversation,
                  messages: conversation.messages.map((message) =>
                    message.idempotencyKey === action.idempotencyKey
                      ? { ...message, error: action.error }
                      : message,
                  ),
                }
              : conversation,
        ),
      };
    case "settings":
      return { ...state, settings: action.settings };
    case "reset":
      if (action.conversationsOnly) {
        return { ...state, conversations: [] };
      }
      if (action.documentsOnly) {
        return { ...state, documents: [] };
      }
      return initialState;
  }
}

interface WorkspaceContextValue extends WorkspaceState {
  hydrated: boolean;
  loading: boolean;
  loadError: string | null;
  refreshWorkspace(): Promise<void>;
  addFiles(files: File[]): Promise<{ added: number; skipped: string[] }>;
  retryDocument(id: string): Promise<void>;
  cancelDocument(id: string): void;
  deleteDocuments(ids: string[]): Promise<void>;
  createConversation(documentIds: string[], scopeMode: ScopeMode): Promise<Conversation>;
  submitMessage(
    conversationId: string,
    question: string,
    documentIds: string[],
    scopeMode: ScopeMode,
  ): Promise<ChatSubmissionResult>;
  retryAnswer(
    conversationId: string,
    question: string,
    documentIds: string[],
    scopeMode: ScopeMode,
    idempotencyKey?: string,
  ): Promise<ChatSubmissionResult>;
  renameConversation(id: string, title: string): Promise<void>;
  deleteConversation(id: string): Promise<void>;
  setSettings(settings: WorkspaceSettings): Promise<void>;
  resetWorkspace(mode?: "all" | "documents" | "conversations"): void;
  setFeedback(
    conversationId: string,
    messageId: string,
    feedback: Message["feedback"],
  ): void;
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(
    reducer,
    usesHttpApi ? emptyState : initialState,
  );
  const [hydrated, setHydrated] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const uploadControllers = useRef(new Map<string, AbortController>());

  const refreshWorkspace = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      if (usesHttpApi) {
        await getOwnerSession();
        const [documents, conversations, settings] = await Promise.all([
          api.listDocuments(),
          api.listConversations(),
          api.getSettings(),
        ]);
        dispatch({
          type: "hydrate",
          state: { documents, conversations, settings },
        });
      } else {
        const saved = localStorage.getItem(storageKey);
        if (saved) {
          const parsed = JSON.parse(saved) as Partial<WorkspaceState>;
          dispatch({
            type: "hydrate",
            state: {
              documents: parsed.documents ?? seedDocuments,
              conversations: parsed.conversations ?? seedConversations,
              settings: parsed.settings ?? seedSettings,
            },
          });
        } else {
          dispatch({ type: "hydrate", state: initialState });
        }
      }
    } catch (error) {
      setLoadError(
        getErrorMessage(error, "The workspace could not be loaded."),
      );
    } finally {
      setHydrated(true);
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const task = Promise.resolve().then(refreshWorkspace);
    void task;
  }, [refreshWorkspace]);

  useEffect(() => {
    if (!hydrated || usesHttpApi) {
      return;
    }
    try {
      localStorage.setItem(storageKey, JSON.stringify(state));
    } catch (error) {
      const message = getErrorMessage(error, "The workspace could not be saved locally.");
      window.setTimeout(() => setLoadError(message), 0);
    }
  }, [hydrated, state]);

  const submitChat = useCallback(async (
    conversationId: string,
    question: string,
    documentIds: string[],
    scopeMode: ScopeMode,
    idempotencyKey: string,
    addUserMessage: boolean,
  ): Promise<ChatSubmissionResult> => {
    const currentConversation = state.conversations.find(
      (item) => item.id === conversationId,
    );
    if (currentConversation) {
      dispatch({
        type: "conversation-upsert",
        conversation: { ...currentConversation, documentIds, scopeMode },
      });
    }
    if (addUserMessage) {
      dispatch({
        type: "message-add",
        conversationId,
        message: {
          id: newId("msg"),
          role: "user",
          content: question,
          createdAt: new Date().toISOString(),
          citations: [],
          idempotencyKey,
        },
      });
    }

    const request: ChatRequest = {
      conversationId,
      question,
      documentIds,
      scopeMode,
      idempotencyKey,
    };
    try {
      const response = await api.sendChatMessage(request, state.documents);
      dispatch({
        type: "message-failed",
        conversationId,
        idempotencyKey,
      });
      dispatch({
        type: "message-add",
        conversationId,
        message: response.message,
      });

      let warning: string | undefined;
      if (!currentConversation || currentConversation.title === "New research") {
        const title = question.slice(0, 46) || "New research";
        try {
          await api.renameConversation(conversationId, title);
          dispatch({ type: "conversation-title", id: conversationId, title });
        } catch (error) {
          warning = `The answer was saved, but its conversation title could not be updated: ${getErrorMessage(error, "request failed")}`;
        }
      }
      return { status: "sent", idempotencyKey, warning };
    } catch (error) {
      const message = getErrorMessage(error, "The answer could not be generated.");
      dispatch({
        type: "message-failed",
        conversationId,
        idempotencyKey,
        error: message,
      });
      return {
        status: "failed",
        idempotencyKey,
        error: message,
      };
    }
  }, [state.conversations, state.documents]);

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      ...state,
      hydrated,
      loading,
      loadError,
      refreshWorkspace,
      async addFiles(files) {
        const seen = new Set(
          state.documents.map((item) => item.name.toLowerCase()),
        );
        const skipped: string[] = [];
        let added = 0;
        const jobs = files.map(async (file) => {
          if (seen.has(file.name.toLowerCase())) {
            skipped.push(`${file.name} (duplicate)`);
            return;
          }
          seen.add(file.name.toLowerCase());
          if (
            !file.name.toLowerCase().endsWith(".pdf") &&
            file.type !== "application/pdf"
          ) {
            skipped.push(`${file.name} (not a PDF)`);
            return;
          }
          if (file.size > 25 * 1024 * 1024) {
            skipped.push(`${file.name} (over 25 MB)`);
            return;
          }

          const temporaryId = newId("pending-doc");
          const pendingDocument: KnowFlowDocument = {
            id: temporaryId,
            name: file.name,
            size: file.size,
            uploadedAt: new Date().toISOString(),
            pages: 0,
            chunkCount: 0,
            status: "waiting",
            progress: 0,
            summary: "",
            color: "indigo",
          };
          const controller = new AbortController();
          uploadControllers.current.set(temporaryId, controller);
          dispatch({ type: "document-upsert", document: pendingDocument });
          try {
            const result = await api.uploadDocument(file, {
              signal: controller.signal,
              onStage(status, progress) {
                dispatch({
                  type: "document-upsert",
                  document: { ...pendingDocument, status, progress },
                });
              },
            });
            dispatch({ type: "document-delete", id: temporaryId });
            dispatch({
              type: "document-upsert",
              document: {
                ...result.document,
                progress: result.document.progress ?? 100,
              },
            });
            added += 1;
          } catch (error) {
            const message = getErrorMessage(error, "Upload failed.");
            if (usesHttpApi) {
              dispatch({ type: "document-delete", id: temporaryId });
              skipped.push(`${file.name} (${message})`);
            } else {
              dispatch({
                type: "document-upsert",
                document: {
                  ...pendingDocument,
                  status: "failed",
                  progress: 100,
                  error: message,
                },
              });
              added += 1;
            }
          } finally {
            uploadControllers.current.delete(temporaryId);
          }
        });
        await Promise.all(jobs);
        return { added, skipped };
      },
      async retryDocument(id) {
        const document = state.documents.find((item) => item.id === id);
        if (!document) {
          return;
        }
        dispatch({
          type: "document-upsert",
          document: {
            ...document,
            status: "waiting",
            progress: 0,
            error: undefined,
          },
        });
        const controller = new AbortController();
        uploadControllers.current.set(id, controller);
        try {
          const result = await api.retryDocument(document, {
            signal: controller.signal,
            onStage(status, progress) {
              dispatch({
                type: "document-upsert",
                document: { ...document, status, progress, error: undefined },
              });
            },
          });
          dispatch({
            type: "document-upsert",
            document: { ...result, progress: result.progress ?? 100 },
          });
        } catch (error) {
          if (
            controller.signal.reason !== "workspace-reset" &&
            controller.signal.reason !== "document-deleted"
          ) {
            dispatch({
              type: "document-upsert",
              document: {
                ...document,
                status: "failed",
                error: getErrorMessage(error, "Retry failed."),
              },
            });
          }
        } finally {
          uploadControllers.current.delete(id);
        }
      },
      cancelDocument(id) {
        const controller = uploadControllers.current.get(id);
        if (controller) {
          controller.abort();
          return;
        }
        const document = state.documents.find((item) => item.id === id);
        if (document && !["indexed", "failed", "deleted"].includes(document.status)) {
          dispatch({
            type: "document-upsert",
            document: {
              ...document,
              status: "failed",
              progress: 100,
              error: "Processing was cancelled.",
            },
          });
        }
      },
      async deleteDocuments(ids) {
        ids.forEach((id) =>
          uploadControllers.current.get(id)?.abort("document-deleted"),
        );
        await Promise.all(ids.map((id) => api.deleteDocument(id)));
        ids.forEach((id) => dispatch({ type: "document-delete", id }));
      },
      async createConversation(documentIds, scopeMode) {
        const conversation = await api.createConversation(documentIds, scopeMode);
        dispatch({ type: "conversation-upsert", conversation });
        return conversation;
      },
      async submitMessage(conversationId, question, documentIds, scopeMode) {
        return submitChat(
          conversationId,
          question,
          documentIds,
          scopeMode,
          crypto.randomUUID(),
          true,
        );
      },
      async retryAnswer(
        conversationId,
        question,
        documentIds,
        scopeMode,
        idempotencyKey,
      ) {
        const requestKey = idempotencyKey ?? crypto.randomUUID();
        return submitChat(
          conversationId,
          question,
          documentIds,
          scopeMode,
          requestKey,
          !idempotencyKey,
        );
      },
      async renameConversation(id, title) {
        await api.renameConversation(id, title);
        const current = state.conversations.find((item) => item.id === id);
        if (current) {
          dispatch({
            type: "conversation-upsert",
            conversation: {
              ...current,
              title,
              updatedAt: new Date().toISOString(),
            },
          });
        }
      },
      async deleteConversation(id) {
        await api.deleteConversation(id);
        dispatch({ type: "conversation-delete", id });
      },
      async setSettings(settings) {
        const savedSettings = await api.updateSettings(settings);
        dispatch({ type: "settings", settings: savedSettings });
      },
      resetWorkspace(mode) {
        if (usesHttpApi) {
          setLoadError("Workspace reset is only available in demo mode.");
          return;
        }
        if (mode !== "conversations") {
          uploadControllers.current.forEach((controller) =>
            controller.abort("workspace-reset"),
          );
          uploadControllers.current.clear();
        }
        dispatch({
          type: "reset",
          conversationsOnly: mode === "conversations",
          documentsOnly: mode === "documents",
        });
      },
      setFeedback(conversationId, messageId, feedback) {
        const conversation = state.conversations.find(
          (item) => item.id === conversationId,
        );
        if (!conversation) {
          return;
        }
        dispatch({
          type: "conversation-upsert",
          conversation: {
            ...conversation,
            messages: conversation.messages.map((message) =>
              message.id === messageId ? { ...message, feedback } : message,
            ),
          },
        });
      },
    }),
    [state, hydrated, loading, loadError, refreshWorkspace, submitChat],
  );

  return (
    <WorkspaceContext.Provider value={value}>
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace() {
  const context = useContext(WorkspaceContext);
  if (!context) {
    throw new Error("useWorkspace must be used inside WorkspaceProvider");
  }
  return context;
}
