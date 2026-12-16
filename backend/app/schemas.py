from datetime import datetime
from typing import Annotated, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


DocumentStatus = Literal[
    "waiting",
    "uploading",
    "extracting",
    "chunking",
    "embedding",
    "indexing",
    "indexed",
    "failed",
    "deleted",
]

EvidenceStatus = Literal["sufficient", "partial", "insufficient"]
ScopeMode = Literal["all", "selected", "single"]


class DocumentChunk(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    document_id: str
    page: int
    text: str


class KnowFlowDocument(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    size: int
    uploaded_at: datetime
    pages: int
    chunk_count: int
    status: DocumentStatus
    progress: Optional[int] = None
    summary: str
    color: str
    error: Optional[str] = None


class Citation(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    document_id: str
    page: int
    chunk_id: str
    passage: str
    relevance: float


class Message(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    citations: list[Citation] = []
    evidence: Optional[EvidenceStatus] = None
    feedback: Optional[Literal["helpful", "not-helpful"]] = None
    idempotency_key: Optional[str] = None


class Conversation(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    document_ids: list[str]
    scope_mode: ScopeMode
    messages: list[Message] = []
    created_at: datetime
    updated_at: datetime


class ChatRequest(BaseModel):
    conversation_id: str
    question: str
    document_ids: list[str]
    scope_mode: ScopeMode
    idempotency_key: Optional[str] = None


class ChatResponse(BaseModel):
    message: Message
    conversation_id: str


class UploadResult(BaseModel):
    document: KnowFlowDocument
    simulated: bool


class WorkspaceSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    display_name: str
    email: str
    workspace_name: str
    provider: str
    top_k: int
    default_scope: ScopeMode


class WorkspaceStats(BaseModel):
    total_documents: int
    indexed_documents: int
    processing_documents: int
    conversations: int


class HealthResponse(BaseModel):
    status: str
    env: str
    llm: dict
    storage: str
    chroma: str
    models_loaded: bool


class ErrorResponse(BaseModel):
    detail: str
