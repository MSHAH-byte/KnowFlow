"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import ReactMarkdown from "react-markdown";
import {
  ArrowRight,
  Check,
  ChevronDown,
  Clipboard,
  FileText,
  Lightbulb,
  LoaderCircle,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  RefreshCw,
  Send,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  X,
} from "lucide-react";
import { useWorkspace } from "@/context/workspace-context";
import { Button } from "@/components/ui/button";
import { EvidenceBadge } from "@/components/ui/status-badge";
import { formatDate } from "@/lib/format";
import { usesHttpApi } from "@/lib/api";
import type { Citation, Conversation, ScopeMode } from "@/types/knowflow";

const starterPrompts = [
  "Summarize the key findings",
  "What are the strongest recommendations?",
  "Compare the main arguments",
  "What should I investigate next?",
];

export function ChatWorkspace({
  routeConversationId,
}: {
  routeConversationId?: string;
}) {
  const router = useRouter();
  const params = useSearchParams();
  const {
    documents,
    conversations,
    settings,
    loading,
    loadError,
    refreshWorkspace,
    createConversation,
    submitMessage,
    retryAnswer,
    setFeedback,
  } = useWorkspace();
  const indexedDocs = documents.filter((item) => item.status === "indexed");
  const conversation: Conversation | undefined = conversations.find(
    (item) => item.id === routeConversationId,
  );
  const initialDocId = params.get("docId");
  const [scopeSelection, setScopeSelection] = useState<{
    conversationId: string | undefined;
    scopeMode: ScopeMode;
    selectedIds: string[];
  } | null>(null);
  const activeSelection =
    scopeSelection?.conversationId === routeConversationId ? scopeSelection : null;
  const scopeMode =
    activeSelection?.scopeMode ??
    conversation?.scopeMode ??
    (initialDocId ? "single" : settings.defaultScope);
  const selectedIds =
    activeSelection?.selectedIds ??
    conversation?.documentIds.filter((id) =>
      indexedDocs.some((doc) => doc.id === id),
    ) ??
    (initialDocId && indexedDocs.some((doc) => doc.id === initialDocId)
      ? [initialDocId]
      : scopeMode === "single"
        ? indexedDocs.slice(0, 1).map((doc) => doc.id)
        : []);
  const [scopeOpen, setScopeOpen] = useState(false);
  const [draft, setDraft] = useState(() => params.get("prompt") ?? "");
  const [sending, setSending] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [chatNotice, setChatNotice] = useState<string | null>(null);
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const [copiedId, setCopiedId] = useState("");
  const [retryingMessageId, setRetryingMessageId] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);
  const currentId = routeConversationId;
  const effectiveIds =
    scopeMode === "all"
      ? indexedDocs.map((doc) => doc.id)
      : selectedIds.filter((id) => indexedDocs.some((doc) => doc.id === id));
  const sources = indexedDocs.filter((doc) => effectiveIds.includes(doc.id));
  const citations =
    conversation?.messages
      .filter((message) => message.role === "assistant")
      .flatMap((message) => message.citations) ?? [];

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [conversation?.messages.length, sending]);

  const send = async (text = draft) => {
    const question = text.trim();
    if (!question || sending) {
      return;
    }
    if (!effectiveIds.length) {
      setScopeOpen(true);
      return;
    }

    setDraft("");
    setSending(true);
    setChatError(null);
    setChatNotice(null);
    try {
      let activeConversationId = currentId;
      if (!activeConversationId || !conversation) {
        const created = await createConversation(effectiveIds, scopeMode);
        activeConversationId = created.id;
        router.push(`/chat/${created.id}`);
      }
      const result = await submitMessage(
        activeConversationId,
        question,
        effectiveIds,
        scopeMode,
      );
      if (result.status === "failed") {
        setDraft(question);
        setChatError(result.error);
      } else if (result.warning) {
        setChatNotice(result.warning);
      }
    } catch (error) {
      setDraft(question);
      setChatError(
        error instanceof Error ? error.message : "The conversation could not be started.",
      );
    } finally {
      setSending(false);
    }
  };

  const setMode = (mode: ScopeMode) => {
    let nextIds = selectedIds;
    if (mode === "all") nextIds = [];
    else if (mode === "single" && selectedIds.length > 1) nextIds = [selectedIds[0]];
    else if (!selectedIds.length && indexedDocs.length) nextIds = [indexedDocs[0].id];
    setScopeSelection({ conversationId: routeConversationId, scopeMode: mode, selectedIds: nextIds });
  };

  const copy = async (id: string, content: string) => {
    try {
      await navigator.clipboard.writeText(content);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId(""), 1400);
    } catch {
      setChatError("Could not copy the answer to the clipboard.");
    }
  };

  const retryResponse = async (messageId: string) => {
    if (!conversation || !currentId || retryingMessageId) {
      return;
    }
    const at = conversation.messages.findIndex((message) => message.id === messageId);
    const question = [...conversation.messages.slice(0, at)]
      .reverse()
      .find((message) => message.role === "user")?.content;
    if (!question) {
      return;
    }
    setRetryingMessageId(messageId);
    setChatError(null);
    try {
      const result = await retryAnswer(
        currentId,
        question,
        effectiveIds,
        scopeMode,
      );
      if (result.status === "failed") {
        setChatError(result.error);
      } else if (result.warning) {
        setChatNotice(result.warning);
      }
    } finally {
      setRetryingMessageId("");
    }
  };

  const retryFailedRequest = async (
    messageId: string,
    question: string,
    idempotencyKey?: string,
  ) => {
    if (!conversation || !currentId || retryingMessageId || !idempotencyKey) {
      return;
    }
    setRetryingMessageId(messageId);
    setChatError(null);
    try {
      const result = await retryAnswer(
        currentId,
        question,
        effectiveIds,
        scopeMode,
        idempotencyKey,
      );
      if (result.status === "failed") {
        setChatError(result.error);
      } else if (result.warning) {
        setChatNotice(result.warning);
      }
    } finally {
      setRetryingMessageId("");
    }
  };

  const startNew = () => {
    setDraft("");
    setChatError(null);
    setChatNotice(null);
    router.push("/chat");
  };

  return (
    <div
      className={`chat-layout ${inspectorOpen ? "inspector-visible" : "inspector-hidden"}`}
    >
      <section className="chat-main">
        <div className="chat-heading">
          <div className="chat-title-wrap">
            <span className="chat-bot-icon">
              <Sparkles size={17} />
            </span>
            <div>
              <h1>{conversation?.title ?? "AI research"}</h1>
              <p>
                {conversation
                  ? `Updated ${formatDate(conversation.updatedAt, { month: "short", day: "numeric" })}`
                  : "Ask grounded questions across your documents"}
              </p>
            </div>
          </div>
          <div className="chat-heading-actions">
            <button className="chat-icon-button" title="New conversation" onClick={startNew}>
              <Plus size={17} />
              <span>New</span>
            </button>
            <button
              className="chat-icon-button inspector-toggle"
              onClick={() => setInspectorOpen(!inspectorOpen)}
              title={inspectorOpen ? "Hide sources" : "Show sources"}
            >
              {inspectorOpen ? <PanelRightClose size={17} /> : <PanelRightOpen size={17} />}
              <span>Sources</span>
            </button>
          </div>
        </div>
        <div className="chat-scope-bar">
          <div className="scope-wrap">
            <button
              className="scope-trigger"
              aria-expanded={scopeOpen}
              onClick={() => setScopeOpen(!scopeOpen)}
            >
              <span className="scope-icon"><FileText size={15} /></span>
              <span className="scope-trigger-label">
                <small>SEARCHING IN</small>
                <b>
                  {scopeMode === "all"
                    ? "All indexed documents"
                    : `${sources.length} selected document${sources.length === 1 ? "" : "s"}`}
                </b>
              </span>
              <ChevronDown size={15} />
            </button>
            {scopeOpen && (
              <>
                <button
                  className="popover-scrim"
                  aria-label="Close document selector"
                  onClick={() => setScopeOpen(false)}
                />
                <div className="scope-popover">
                  <div className="scope-popover-head">
                    <b>Choose sources</b>
                    <button className="icon-button" aria-label="Close selector" onClick={() => setScopeOpen(false)}>
                      <X size={15} />
                    </button>
                  </div>
                  <button
                    className={`scope-mode-row ${scopeMode === "all" ? "scope-mode-active" : ""}`}
                    onClick={() => setMode("all")}
                  >
                    <span className="radio-dot" />
                    <span>
                      <b>All indexed documents</b>
                      <small>Search your full library ({indexedDocs.length})</small>
                    </span>
                    {scopeMode === "all" && <Check size={15} />}
                  </button>
                  <div className="scope-divider" />
                  <div className="scope-list-caption">SELECT INDIVIDUAL SOURCES</div>
                  {indexedDocs.map((doc) => (
                    <label className="scope-doc-option" key={doc.id}>
                      <input
                        type="checkbox"
                        checked={selectedIds.includes(doc.id)}
                        onChange={(event) => {
                          const next = event.target.checked
                            ? [...selectedIds, doc.id]
                            : selectedIds.filter((id) => id !== doc.id);
                          setScopeSelection({
                            conversationId: routeConversationId,
                            scopeMode: next.length === 1 ? "single" : "selected",
                            selectedIds: next,
                          });
                        }}
                      />
                      <span className="scope-doc-pdf">PDF</span>
                      <span className="scope-doc-name">{doc.name}</span>
                      <small>{doc.pages} p</small>
                    </label>
                  ))}
                  {indexedDocs.length === 0 && (
                    <p className="scope-empty">Index a document before starting a research chat.</p>
                  )}
                  <div className="scope-popover-foot">
                    <span>{sources.length} source{sources.length === 1 ? "" : "s"} selected</span>
                    <Button variant="primary" size="sm" onClick={() => setScopeOpen(false)}>
                      Apply sources
                    </Button>
                  </div>
                </div>
              </>
            )}
          </div>
          <span className="scope-note">
            <span className="demo-note-dot" />
            {usesHttpApi ? "Answers use the selected indexed documents" : "Demo uses mock answers"}
          </span>
        </div>
        {loadError && (
          <div className="error-callout" role="alert">
            <span>{loadError}</span>
            <Button size="sm" onClick={() => void refreshWorkspace()}>Retry loading</Button>
          </div>
        )}
        {chatError && <div className="error-callout" role="alert">{chatError}</div>}
        {chatNotice && <div className="notice-box" role="status">{chatNotice}</div>}
        {loading && !conversations.length && (
          <div className="workspace-loading" role="status">
            <LoaderCircle className="spin" size={18} /> Loading conversations and documents…
          </div>
        )}
        <div className="chat-scroll-area">
          {conversation?.messages.length ? (
            <div className="message-list">
              {conversation.messages.map((message) => (
                <article className={`message-row message-${message.role}`} key={message.id}>
                  <div className={`message-avatar avatar-${message.role}`}>
                    {message.role === "assistant" ? <Sparkles size={15} /> : "AM"}
                  </div>
                  <div className="message-content-wrap">
                    <div className="message-meta">
                      <b>{message.role === "assistant" ? "KnowFlow AI" : "You"}</b>
                      <time>
                        {new Intl.DateTimeFormat("en", {
                          hour: "numeric",
                          minute: "2-digit",
                        }).format(new Date(message.createdAt))}
                      </time>
                    </div>
                    {message.role === "assistant" && message.evidence && (
                      <EvidenceBadge status={message.evidence} />
                    )}
                    <div className={`markdown-content ${message.role === "user" ? "user-bubble" : ""}`}>
                      <ReactMarkdown
                        components={{
                          a: ({ children, ...props }) => (
                            <button
                              className="inline-citation-link"
                              onClick={() => {
                                const number = Number(props.href?.replace("citation-", ""));
                                const citation = message.citations[number - 1];
                                if (citation) {
                                  setActiveCitation(citation);
                                  setInspectorOpen(true);
                                }
                              }}
                            >
                              {children}
                            </button>
                          ),
                          code: ({ children }) => <code className="inline-code">{children}</code>,
                        }}
                      >
                        {message.content}
                      </ReactMarkdown>
                    </div>
                    {message.error && message.idempotencyKey && (
                      <div className="failed-message" role="alert">
                        <span>{message.error}</span>
                        <Button
                          size="sm"
                          disabled={!!retryingMessageId}
                          onClick={() =>
                            void retryFailedRequest(
                              message.id,
                              message.content,
                              message.idempotencyKey,
                            )
                          }
                        >
                          {retryingMessageId === message.id ? (
                            <LoaderCircle className="spin" size={14} />
                          ) : (
                            <RefreshCw size={14} />
                          )}
                          Retry
                        </Button>
                      </div>
                    )}
                    {message.citations.length > 0 && (
                      <div className="message-citations">
                        <span>Sources</span>
                        {message.citations.map((citation, index) => {
                          const doc = documents.find((item) => item.id === citation.documentId);
                          return (
                            <button
                              key={citation.id}
                              className={`citation-pill ${activeCitation?.id === citation.id ? "citation-pill-active" : ""}`}
                              onClick={() => {
                                setActiveCitation(citation);
                                setInspectorOpen(true);
                              }}
                            >
                              <span>{index + 1}</span>
                              {doc?.name.replace(/\.pdf$/i, "") ?? "Removed document"}
                              <i>p. {citation.page}</i>
                            </button>
                          );
                        })}
                      </div>
                    )}
                    {message.role === "assistant" && (
                      <div className="message-tools">
                        <button onClick={() => void copy(message.id, message.content)}>
                          {copiedId === message.id ? <Check size={14} /> : <Clipboard size={14} />}
                          {copiedId === message.id ? "Copied" : "Copy"}
                        </button>
                        <button
                          aria-label="Retry response"
                          title="Retry response"
                          disabled={!!retryingMessageId}
                          onClick={() => void retryResponse(message.id)}
                        >
                          {retryingMessageId === message.id ? (
                            <LoaderCircle className="spin" size={14} />
                          ) : (
                            <RefreshCw size={14} />
                          )}
                        </button>
                        {conversation && (
                          <>
                            <button
                              aria-label="Helpful response"
                              className={message.feedback === "helpful" ? "feedback-active" : ""}
                              onClick={() => setFeedback(conversation.id, message.id, "helpful")}
                            >
                              <ThumbsUp size={14} />
                            </button>
                            <button
                              aria-label="Not helpful"
                              className={message.feedback === "not-helpful" ? "feedback-active" : ""}
                              onClick={() => setFeedback(conversation.id, message.id, "not-helpful")}
                            >
                              <ThumbsDown size={14} />
                            </button>
                          </>
                        )}
                      </div>
                    )}
                  </div>
                </article>
              ))}
            </div>
          ) : !loading && (
            <div className="chat-empty">
              <div className="chat-empty-mark"><Sparkles size={21} /></div>
              <span className="eyebrow">YOUR RESEARCH COPILOT</span>
              <h2>{conversation ? "What would you like to explore?" : "What would you like to know?"}</h2>
              <p>Ask questions across your documents and follow every answer back to its source.</p>
              {sources.length > 0 ? (
                <div className="starter-grid">
                  {starterPrompts.map((prompt) => (
                    <button key={prompt} onClick={() => void send(prompt)}>
                      <span><Lightbulb size={15} /></span>
                      {prompt}
                      <ArrowRight size={14} />
                    </button>
                  ))}
                </div>
              ) : (
                <div className="empty-source-notice">
                  <FileText size={17} />
                  <span>Select indexed documents above, or <Link href="/documents">add a PDF</Link> to begin.</span>
                </div>
              )}
            </div>
          )}
          {sending && (
            <div className="thinking-row">
              <div className="message-avatar avatar-assistant"><Sparkles size={15} /></div>
              <span className="thinking-dots"><i /><i /><i /></span>
              <span>Checking your sources…</span>
            </div>
          )}
          <div ref={bottomRef} />
        </div>
        <div className="composer-area">
          <div className="composer-box">
            <textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void send();
                }
              }}
              placeholder={sources.length ? "Ask a question about your documents…" : "Select at least one indexed document to start"}
              aria-label="Your question"
              rows={1}
            />
            <button
              className="send-button"
              aria-label="Send question"
              disabled={!draft.trim() || sending || !effectiveIds.length}
              onClick={() => void send()}
            >
              {sending ? <LoaderCircle className="spin" size={17} /> : <Send size={17} />}
            </button>
          </div>
          <div className="composer-foot">
            <span><kbd>Enter</kbd> to send · <kbd>Shift + Enter</kbd> for a new line</span>
            <span><Sparkles size={12} /> {usesHttpApi ? "Grounded answers · inspect cited passages" : "Simulated answer · inspect sources"}</span>
          </div>
        </div>
      </section>
      {inspectorOpen && (
        <aside className="source-inspector">
          <div className="inspector-header">
            <div>
              <span className="eyebrow">RESEARCH CONTEXT</span>
              <h2>Sources <span>{citations.length}</span></h2>
            </div>
            <button className="icon-button" aria-label="Close sources panel" onClick={() => setInspectorOpen(false)}>
              <X size={17} />
            </button>
          </div>
          <div className="inspector-body">
            {citations.length ? (
              <>
                <p className="inspector-intro">
                  {usesHttpApi
                    ? "Passages retrieved from the selected documents and cited by this conversation."
                    : "Source passages shown for this demo conversation."}
                </p>
                {citations.map((citation, index) => (
                  <CitationCard
                    key={citation.id}
                    citation={citation}
                    index={index + 1}
                    active={activeCitation?.id === citation.id}
                    onSelect={() => setActiveCitation(citation)}
                    documentName={
                      documents.find((doc) => doc.id === citation.documentId)?.name ??
                      "Removed document"
                    }
                  />
                ))}
              </>
            ) : (
              <div className="inspector-empty">
                <div><FileText size={20} /></div>
                <b>No sources yet</b>
                <p>Ask a question to see the passages that support your answer.</p>
              </div>
            )}
            <div className="source-list-box">
              <div className="section-label">CURRENT SCOPE <span>{sources.length}</span></div>
              {sources.slice(0, 5).map((doc) => (
                <div className="scope-source-row" key={doc.id}>
                  <span className="scope-doc-pdf">PDF</span>
                  <span>{doc.name}</span>
                </div>
              ))}
              {sources.length > 5 && <small className="more-sources">+{sources.length - 5} more sources</small>}
              {sources.length === 0 && <small className="more-sources">No indexed documents selected.</small>}
            </div>
          </div>
          <div className="inspector-foot">
            <span className="demo-note-dot" />
            <span>{usesHttpApi ? "Answers are grounded in retrieved source passages." : "Source details are illustrative in demo mode."}</span>
          </div>
        </aside>
      )}
    </div>
  );
}

function CitationCard({
  citation,
  index,
  active,
  onSelect,
  documentName,
}: {
  citation: Citation;
  index: number;
  active: boolean;
  onSelect: () => void;
  documentName: string;
}) {
  return (
    <button
      className={`source-card ${active ? "source-card-active" : ""}`}
      onClick={onSelect}
    >
      <div className="source-card-top">
        <span className="citation-number">{index}</span>
        <span className="source-page">Page {citation.page}</span>
        <span className="source-score">{citation.relevance.toFixed(2)} match</span>
      </div>
      <b className="source-doc-title">{documentName}</b>
      <p>“{citation.passage}”</p>
      <div className="source-chunk">
        <span>Chunk</span>
        <code>{citation.chunkId}</code>
      </div>
    </button>
  );
}
