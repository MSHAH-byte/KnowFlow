from datetime import datetime, timedelta, timezone
from typing import Optional, List
from uuid import UUID

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    User,
    AuthSession,
    WorkspaceSettings,
    Document,
    Chunk,
    Conversation,
    ConversationDocument,
    Message,
    Citation,
)


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_id: UUID) -> Optional[User]:
        return self.db.get(User, user_id)

    def get_by_email(self, email: str) -> Optional[User]:
        return self.db.scalar(
            select(User).where(func.lower(User.email) == email.strip().lower())
        )

    def create(self, email: str, display_name: str = "") -> User:
        user = User(email=email, display_name=display_name)
        self.db.add(user)
        self.db.flush()
        return user

    def get_or_create_default(self, email: str, display_name: str = "Demo User") -> User:
        user = self.get_by_email(email)
        if not user:
            user = self.create(email=email, display_name=display_name)
        return user


class AuthSessionRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, user_id: UUID, token_hash: str, expires_at: datetime) -> AuthSession:
        session = AuthSession(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        self.db.add(session)
        self.db.flush()
        return session

    def get_active(self, token_hash: str, now: datetime) -> Optional[AuthSession]:
        return self.db.scalar(
            select(AuthSession).where(
                AuthSession.token_hash == token_hash,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
            )
        )

    def revoke(self, token_hash: str, now: datetime) -> None:
        self.db.execute(
            update(AuthSession)
            .where(
                AuthSession.token_hash == token_hash,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

class WorkspaceSettingsRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_user_id(self, user_id: UUID) -> Optional[WorkspaceSettings]:
        return self.db.get(WorkspaceSettings, user_id)

    def upsert(
        self,
        user_id: UUID,
        display_name: str = "",
        email: str = "",
        workspace_name: str = "",
        provider: str = "Groq",
        top_k: int = 10,
        default_scope: str = "all",
    ) -> WorkspaceSettings:
        settings = self.get_by_user_id(user_id)
        if settings:
            settings.display_name = display_name
            settings.email = email
            settings.workspace_name = workspace_name
            settings.provider = provider
            settings.top_k = top_k
            settings.default_scope = default_scope
        else:
            settings = WorkspaceSettings(
                user_id=user_id,
                display_name=display_name,
                email=email,
                workspace_name=workspace_name,
                provider=provider,
                top_k=top_k,
                default_scope=default_scope,
            )
            self.db.add(settings)
        self.db.flush()
        return settings


class DocumentRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_id: UUID, document_id: UUID) -> Optional[Document]:
        return self.db.scalar(
            select(Document).where(
                Document.id == document_id, Document.user_id == user_id
            )
        )

    def list_by_user(self, user_id: UUID) -> List[Document]:
        return list(
            self.db.scalars(
                select(Document)
                .where(Document.user_id == user_id)
                .order_by(Document.created_at.desc())
            )
        )

    def create(
        self,
        user_id: UUID,
        name: str,
        size_bytes: int,
        storage_provider: str,
        storage_key: str,
        sha256: Optional[str] = None,
    ) -> Document:
        doc = Document(
            user_id=user_id,
            name=name,
            size_bytes=size_bytes,
            storage_provider=storage_provider,
            storage_key=storage_key,
            sha256=sha256,
            status="waiting",
        )
        self.db.add(doc)
        self.db.flush()
        return doc

    def update_status(
        self, user_id: UUID, document_id: UUID, status: str, progress: int = 0, error: Optional[str] = None
    ) -> Optional[Document]:
        doc = self.get_by_id(user_id, document_id)
        if doc:
            doc.status = status
            doc.progress = progress
            doc.error = error
            self.db.flush()
        return doc

    def update_indexed(
        self, user_id: UUID, document_id: UUID, page_count: int, chunk_count: int, summary: str = ""
    ) -> Optional[Document]:
        doc = self.get_by_id(user_id, document_id)
        if doc:
            doc.status = "indexed"
            doc.progress = 100
            doc.page_count = page_count
            doc.chunk_count = chunk_count
            doc.summary = summary
            self.db.flush()
        return doc

    def delete(self, user_id: UUID, document_id: UUID) -> bool:
        doc = self.get_by_id(user_id, document_id)
        if doc:
            self.db.delete(doc)
            self.db.flush()
            return True
        return False


class ChunkRepository:
    def __init__(self, db: Session):
        self.db = db

    def create_batch(self, chunks: List[Chunk]) -> None:
        self.db.add_all(chunks)
        self.db.flush()

    def get_by_document(self, user_id: UUID, document_id: UUID) -> List[Chunk]:
        return list(
            self.db.scalars(
                select(Chunk)
                .where(Chunk.user_id == user_id, Chunk.document_id == document_id)
                .order_by(Chunk.chunk_index_global)
            )
        )

    def delete_by_document(self, user_id: UUID, document_id: UUID) -> int:
        chunks = self.get_by_document(user_id, document_id)
        for chunk in chunks:
            self.db.delete(chunk)
        self.db.flush()
        return len(chunks)


class ConversationRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_id: UUID, conversation_id: UUID) -> Optional[Conversation]:
        return self.db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id, Conversation.user_id == user_id
            )
        )

    def list_by_user(self, user_id: UUID) -> List[Conversation]:
        return list(
            self.db.scalars(
                select(Conversation)
                .where(Conversation.user_id == user_id)
                .order_by(Conversation.updated_at.desc())
            )
        )

    def create(
        self, user_id: UUID, title: str = "New research", scope_mode: str = "all"
    ) -> Conversation:
        conv = Conversation(
            user_id=user_id, title=title, scope_mode=scope_mode
        )
        self.db.add(conv)
        self.db.flush()
        return conv

    def update_title(self, user_id: UUID, conversation_id: UUID, title: str) -> Optional[Conversation]:
        conv = self.get_by_id(user_id, conversation_id)
        if conv:
            conv.title = title
            self.db.flush()
        return conv

    def update_scope(
        self,
        user_id: UUID,
        conversation_id: UUID,
        scope_mode: str,
        document_ids: List[UUID],
    ) -> Optional[Conversation]:
        conv = self.get_by_id(user_id, conversation_id)
        if not conv:
            return None

        requested_ids = set(document_ids)
        if requested_ids:
            owned_ids = set(
                self.db.scalars(
                    select(Document.id).where(
                        Document.user_id == user_id,
                        Document.id.in_(requested_ids),
                    )
                )
            )
            if owned_ids != requested_ids:
                return None

        conv.scope_mode = scope_mode
        existing_links = {
            link.document_id: link for link in conv.document_links
        }
        for document_id, link in existing_links.items():
            if document_id not in requested_ids:
                self.db.delete(link)
        for document_id in requested_ids - set(existing_links):
            self.db.add(
                ConversationDocument(
                    conversation_id=conversation_id,
                    document_id=document_id,
                )
            )
        self.db.flush()
        return conv

    def add_documents(self, user_id: UUID, conversation_id: UUID, document_ids: List[UUID]) -> bool:
        conv = self.get_by_id(user_id, conversation_id)
        if not conv:
            return False
        requested_ids = set(document_ids)
        if requested_ids:
            owned_ids = set(
                self.db.scalars(
                    select(Document.id).where(
                        Document.user_id == user_id,
                        Document.id.in_(requested_ids),
                    )
                )
            )
            if owned_ids != requested_ids:
                return False

        linked_ids = {
            link.document_id for link in conv.document_links
        }
        for doc_id in requested_ids - linked_ids:
            self.db.add(
                ConversationDocument(
                    conversation_id=conversation_id,
                    document_id=doc_id,
                )
            )
        self.db.flush()
        return True

    def get_document_ids(self, user_id: UUID, conversation_id: UUID) -> List[UUID]:
        conv = self.get_by_id(user_id, conversation_id)
        if not conv:
            return []
        return list(
            self.db.scalars(
                select(ConversationDocument.document_id)
                .where(ConversationDocument.conversation_id == conversation_id)
                .order_by(ConversationDocument.document_id)
            )
        )

    def delete(self, user_id: UUID, conversation_id: UUID) -> bool:
        conv = self.get_by_id(user_id, conversation_id)
        if conv:
            self.db.delete(conv)
            self.db.flush()
            return True
        return False


class MessageRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_id: UUID, message_id: UUID) -> Optional[Message]:
        return self.db.scalar(
            select(Message).where(
                Message.id == message_id, Message.user_id == user_id
            )
        )

    def get_by_conversation(self, user_id: UUID, conversation_id: UUID) -> List[Message]:
        return list(
            self.db.scalars(
                select(Message)
                .where(Message.user_id == user_id, Message.conversation_id == conversation_id)
                .order_by(Message.created_at.asc())
            )
        )

    def create_user_message(
        self,
        user_id: UUID,
        conversation_id: UUID,
        content: str,
        idempotency_key: Optional[str] = None,
        payload_hash: Optional[str] = None,
    ) -> Message:
        msg = Message(
            user_id=user_id,
            conversation_id=conversation_id,
            role="user",
            content=content,
            idempotency_key=idempotency_key,
            payload_hash=payload_hash,
            claim_status="processing" if idempotency_key else None,
        )
        self.db.add(msg)
        self.db.flush()
        return msg

    def create_assistant_message(
        self,
        user_id: UUID,
        conversation_id: UUID,
        content: str,
        evidence: Optional[str] = None,
        llm_provider: Optional[str] = None,
        llm_model: Optional[str] = None,
    ) -> Message:
        msg = Message(
            user_id=user_id,
            conversation_id=conversation_id,
            role="assistant",
            content=content,
            evidence=evidence,
            llm_provider=llm_provider,
            llm_model=llm_model,
        )
        self.db.add(msg)
        self.db.flush()
        return msg

    def get_by_idempotency_key(
        self, conversation_id: UUID, idempotency_key: str
    ) -> Optional[Message]:
        return self.db.scalar(
            select(Message).where(
                Message.conversation_id == conversation_id,
                Message.idempotency_key == idempotency_key,
            )
        )

    def claim_request(
        self,
        user_id: UUID,
        conversation_id: UUID,
        idempotency_key: str,
        payload_hash: str,
        claim_token: str,
        lease_seconds: int,
        content: str = "",
    ) -> tuple[Optional[Message], bool]:
        """Claim a request, or atomically take over a failed/expired claim."""
        now = datetime.now(timezone.utc)
        lease_expires_at = now + timedelta(seconds=lease_seconds)
        existing = self.get_by_idempotency_key(conversation_id, idempotency_key)

        if existing:
            self.db.refresh(existing)
            if existing.payload_hash != payload_hash:
                return None, False
            if existing.claim_status == "completed":
                return existing, False

            takeover = self.db.execute(
                update(Message)
                .where(
                    Message.id == existing.id,
                    Message.claim_token == existing.claim_token,
                    or_(
                        Message.claim_status == "failed",
                        and_(
                            Message.claim_status == "processing",
                            Message.lease_expires_at.is_not(None),
                            Message.lease_expires_at <= now,
                        ),
                    ),
                )
                .values(
                    claim_status="processing",
                    claim_token=claim_token,
                    lease_expires_at=lease_expires_at,
                )
                .execution_options(synchronize_session=False)
            )
            if takeover.rowcount == 1:
                self.db.refresh(existing)
                return existing, True
            self.db.refresh(existing)
            return existing, False

        try:
            with self.db.begin_nested():
                new_message = Message(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    role="user",
                    content=content,
                    idempotency_key=idempotency_key,
                    payload_hash=payload_hash,
                    claim_status="processing",
                    claim_token=claim_token,
                    lease_expires_at=lease_expires_at,
                )
                self.db.add(new_message)
                self.db.flush()
            return new_message, True
        except IntegrityError:
            existing = self.get_by_idempotency_key(
                conversation_id,
                idempotency_key,
            )
            if not existing or existing.payload_hash != payload_hash:
                return None, False
            return existing, False

    def complete_claim(
        self, user_id: UUID, conversation_id: UUID, idempotency_key: str, claim_token: str,
        content: str, evidence: Optional[str], llm_provider: Optional[str], llm_model: Optional[str]
    ) -> Optional[Message]:
        """Complete a claim if still owned. Returns assistant message or None if lost."""
        assistant = Message(
            user_id=user_id,
            conversation_id=conversation_id,
            role="assistant",
            content=content,
            evidence=evidence,
            llm_provider=llm_provider,
            llm_model=llm_model,
        )
        with self.db.begin_nested():
            self.db.add(assistant)
            self.db.flush()
            completed = self.db.execute(
                update(Message)
                .where(
                    Message.user_id == user_id,
                    Message.conversation_id == conversation_id,
                    Message.idempotency_key == idempotency_key,
                    Message.claim_token == claim_token,
                    Message.claim_status == "processing",
                )
                .values(
                    claim_status="completed",
                    assistant_message_id=assistant.id,
                )
                .execution_options(synchronize_session=False)
            )
            if completed.rowcount != 1:
                self.db.delete(assistant)
                self.db.flush()
                return None
            claim = self.get_by_idempotency_key(conversation_id, idempotency_key)
            if claim:
                self.db.refresh(claim)
        return assistant

    def fail_claim(self, conversation_id: UUID, idempotency_key: str, claim_token: str) -> bool:
        failed = self.db.execute(
            update(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.idempotency_key == idempotency_key,
                Message.claim_token == claim_token,
                Message.claim_status == "processing",
            )
            .values(claim_status="failed")
            .execution_options(synchronize_session=False)
        )
        return failed.rowcount == 1

    def renew_claim(
        self,
        conversation_id: UUID,
        idempotency_key: str,
        claim_token: str,
        lease_seconds: int,
    ) -> bool:
        renewed = self.db.execute(
            update(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.idempotency_key == idempotency_key,
                Message.claim_token == claim_token,
                Message.claim_status == "processing",
            )
            .values(
                lease_expires_at=datetime.now(timezone.utc)
                + timedelta(seconds=lease_seconds)
            )
            .execution_options(synchronize_session=False)
        )
        return renewed.rowcount == 1


class CitationRepository:
    def __init__(self, db: Session):
        self.db = db

    def create_batch(self, citations: List[Citation]) -> None:
        self.db.add_all(citations)
        self.db.flush()

    def get_by_message(self, user_id: UUID, message_id: UUID) -> List[Citation]:
        return list(
            self.db.scalars(
                select(Citation).where(
                    Citation.user_id == user_id, Citation.message_id == message_id
                ).order_by(Citation.rank)
            )
        )
