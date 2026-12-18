from datetime import datetime
from typing import Annotated, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
    id: str
    document_id: Optional[str] = Field(alias="documentId")
    page: int
    chunk_id: str = Field(alias="chunkId")
    passage: str
    relevance: float


class Message(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
    id: str
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime = Field(alias="createdAt")
    citations: list[Citation] = Field(default_factory=list)
    evidence: Optional[EvidenceStatus] = None
    feedback: Optional[Literal["helpful", "not-helpful"]] = None
    idempotency_key: Optional[str] = Field(default=None, alias="idempotencyKey")


class Conversation(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
    id: str
    title: str
    document_ids: list[str] = Field(alias="documentIds")
    scope_mode: ScopeMode = Field(alias="scopeMode")
    messages: list[Message] = Field(default_factory=list)
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")


class ConversationCreateRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    document_ids: list[UUID] = Field(default_factory=list, alias="documentIds")
    scope_mode: ScopeMode = Field(alias="scopeMode")

    @field_validator("document_ids")
    @classmethod
    def document_ids_must_be_unique(cls, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise ValueError("Document IDs must be unique")
        return value

    @field_validator("scope_mode")
    @classmethod
    def scope_requires_documents(cls, value: ScopeMode, info):
        document_ids = info.data.get("document_ids", [])
        if value == "single" and len(document_ids) != 1:
            raise ValueError("Single scope requires exactly one document")
        if value == "selected" and not document_ids:
            raise ValueError("Selected scope requires at least one document")
        return value


class ConversationRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("Title cannot be blank")
        return title


class ChatRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    conversation_id: UUID = Field(alias="conversationId")
    question: str = Field(min_length=1, max_length=10000)
    document_ids: list[UUID] = Field(default_factory=list, alias="documentIds")
    scope_mode: ScopeMode = Field(alias="scopeMode")
    idempotency_key: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=64,
        alias="idempotencyKey",
    )

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        question = value.strip()
        if not question:
            raise ValueError("Question cannot be blank")
        return question

    @field_validator("document_ids")
    @classmethod
    def chat_document_ids_must_be_unique(cls, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise ValueError("Document IDs must be unique")
        return value

    @field_validator("scope_mode")
    @classmethod
    def chat_scope_requires_documents(cls, value: ScopeMode, info):
        document_ids = info.data.get("document_ids", [])
        if value == "single" and len(document_ids) != 1:
            raise ValueError("Single scope requires exactly one document")
        if value == "selected" and not document_ids:
            raise ValueError("Selected scope requires at least one document")
        return value


class ChatResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    message: Message
    conversation_id: str = Field(alias="conversationId")


class UploadResult(BaseModel):
    document: KnowFlowDocument
    simulated: bool


class WorkspaceSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    display_name: str
    email: str
    workspace_name: str
    provider: Literal["Groq"] = "Groq"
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
