import { seedConversations, seedDocuments, seedSettings } from "@/data/seed";
import type { ChatResponse, Conversation, DocumentStatus, KnowFlowDocument } from "@/types/knowflow";
import type { KnowFlowApi, UploadCallbacks } from "@/lib/api";

const pause = (ms: number, signal?: AbortSignal) => new Promise<void>((resolve, reject) => {
  if (signal?.aborted) { reject(new DOMException("Processing cancelled", "AbortError")); return; }
  const timer = setTimeout(resolve, ms);
  signal?.addEventListener("abort", () => { clearTimeout(timer); reject(new DOMException("Processing cancelled", "AbortError")); }, { once: true });
});
const id = (prefix: string) => `${prefix}-${crypto.randomUUID()}`;

async function simulateIndex(document: KnowFlowDocument, callbacks?: UploadCallbacks, retry = false): Promise<KnowFlowDocument> {
  const stages: Array<[DocumentStatus, number]> = [["uploading", 12], ["extracting", 34], ["chunking", 52], ["embedding", 73], ["indexing", 91]];
  for (const [status, progress] of stages) {
    callbacks?.onStage(status, progress);
    await pause(500, callbacks?.signal);
  }
  if (!retry && document.name.toLowerCase().includes("fail")) {
    const failed = { ...document, status: "failed" as const, error: "The demo processor could not extract this file. Retry to simulate a successful run." };
    callbacks?.onStage("failed", 100);
    return failed;
  }
  const complete = { ...document, status: "indexed" as const, chunkCount: Math.max(12, Math.round(document.pages * 2.6)), error: undefined };
  callbacks?.onStage("indexed", 100);
  return complete;
}

export const mockApi: KnowFlowApi = {
  async listDocuments() { return structuredClone(seedDocuments); },
  async getDocument(documentId) { return structuredClone(seedDocuments.find((item) => item.id === documentId)); },
  async uploadDocument(file, callbacks) {
    if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") throw new Error("Only PDF files are supported.");
    if (file.size > 25 * 1024 * 1024) throw new Error("Files must be smaller than 25 MB.");
    const document: KnowFlowDocument = { id: id("doc"), name: file.name, size: file.size, uploadedAt: new Date().toISOString(), pages: Math.max(1, Math.round(file.size / 72000)), chunkCount: 0, status: "waiting", summary: "A newly added PDF awaiting simulated processing.", color: "indigo" };
    const result = await simulateIndex(document, callbacks);
    return { document: result, simulated: true };
  },
  async deleteDocument() { await pause(160); },
  async retryDocument(document, callbacks) { return simulateIndex({ ...document, status: "waiting", error: undefined }, callbacks, true); },
  async listConversations() { return structuredClone(seedConversations); },
  async createConversation(documentIds, scopeMode) {
    const conversation: Conversation = { id: id("chat"), title: "New research", documentIds, scopeMode, messages: [], createdAt: new Date().toISOString(), updatedAt: new Date().toISOString() };
    return conversation;
  },
  async getConversation(conversationId) { return structuredClone(seedConversations.find((item) => item.id === conversationId)); },
  async renameConversation() { await pause(80); },
  async deleteConversation() { await pause(120); },
  async sendChatMessage(request, availableDocuments = seedDocuments) {
    await pause(950);
    const chosen = availableDocuments.filter((document) => request.documentIds.includes(document.id) && document.status === "indexed");
    const isUnknown = /favorite|weather|capital of/i.test(request.question);
    const citations = (isUnknown ? [] : chosen.slice(0, 2)).map((document, index) => {
      const page = Math.min(document.pages, 8 + index * 11);
      return {
      id: id("cite"), documentId: document.id, page, chunkId: `${document.id}-p${page}-c${index + 1}`,
      passage: `This simulated source passage from “${document.name}” supports the response by describing a relevant finding, method, or recommendation from the document.`, relevance: 0.89 - index * 0.08,
      };
    });
    const message = {
      id: id("msg"), role: "assistant" as const, createdAt: new Date().toISOString(), citations,
      evidence: (isUnknown ? "insufficient" : chosen.length > 1 ? "sufficient" : "partial") as ChatResponse["message"]["evidence"],
      content: isUnknown
        ? "I couldn’t find enough evidence for that in the selected documents. Try a question about the material in your workspace.\n\n*This is a simulated response. No model was called.*"
        : `Here’s a synthesis based on **${chosen.map((document) => document.name.replace(/\.pdf$/i, "")).join("** and **")}**. The documents point to a practical approach: identify the key constraints, compare the available evidence, and use the strongest recurring findings to guide the next decision. [1](citation-1)${citations.length > 1 ? " [2](citation-2)" : ""}\n\nThis response is part of the KnowFlow demo and illustrates how grounded answers and source references appear. *No model was called.*`,
    };
    return { message, conversationId: request.conversationId };
  },
  async getWorkspaceStats(documents, conversations) {
    return { totalDocuments: documents.filter((document) => document.status !== "deleted").length, indexedDocuments: documents.filter((document) => document.status === "indexed").length, processingDocuments: documents.filter((document) => !["indexed", "failed", "deleted"].includes(document.status)).length, conversations: conversations.length };
  },
  async getSettings() { return structuredClone(seedSettings); },
  async updateSettings(settings) { return settings; },
};

