import pytest

from app.db.models import (
    User,
    WorkspaceSettings,
    Document,
    Chunk,
    Conversation,
    ConversationDocument,
    Message,
    Citation,
)
from app.db.repositories import (
    UserRepository,
    WorkspaceSettingsRepository,
    DocumentRepository,
    ChunkRepository,
    ConversationRepository,
    MessageRepository,
    CitationRepository,
)


def test_user_repository_crud(db_session):
    repo = UserRepository(db_session)

    # Create
    user = repo.create("test@example.com", "Test User")
    assert user.email == "test@example.com"
    assert user.display_name == "Test User"

    # Get by ID
    found = repo.get_by_id(user.id)
    assert found.id == user.id

    # Get by email
    found = repo.get_by_email("test@example.com")
    assert found.id == user.id

    # Get or create default (existing)
    same = repo.get_or_create_default("test@example.com", "Different Name")
    assert same.id == user.id

    # Get or create default (new)
    new_user = repo.get_or_create_default("new@example.com", "New User")
    assert new_user.id != user.id


def test_workspace_settings_repository(db_session):
    repo = WorkspaceSettingsRepository(db_session)
    user = UserRepository(db_session).create("settings@test.com", "Alex")
    user_id = user.id

    # Upsert new
    settings = repo.upsert(user_id, display_name="Alex", workspace_name="Test WS")
    assert settings.user_id == user_id
    assert settings.display_name == "Alex"
    assert settings.workspace_name == "Test WS"
    assert settings.provider == "Groq"
    assert settings.top_k == 10
    assert settings.default_scope == "all"

    # Upsert existing (update)
    updated = repo.upsert(user_id, display_name="Alex Updated", top_k=15)
    assert updated.user_id == settings.user_id
    assert updated.display_name == "Alex Updated"
    assert updated.top_k == 15

    # Get by user_id
    found = repo.get_by_user_id(user_id)
    assert found.display_name == "Alex Updated"


def test_document_repository_user_isolation(db_session):
    user1 = UserRepository(db_session).create("user1@test.com")
    user2 = UserRepository(db_session).create("user2@test.com")
    repo = DocumentRepository(db_session)

    # User1 creates document
    doc1 = repo.create(user1.id, "doc1.pdf", 1024, "local", "user1/doc1.pdf")

    # User1 can see their document
    found = repo.get_by_id(user1.id, doc1.id)
    assert found is not None
    assert found.name == "doc1.pdf"

    # User2 cannot see user1's document
    found = repo.get_by_id(user2.id, doc1.id)
    assert found is None

    # User2 creates their own document
    doc2 = repo.create(user2.id, "doc2.pdf", 2048, "local", "user2/doc2.pdf")

    # List isolation
    user1_docs = repo.list_by_user(user1.id)
    assert len(user1_docs) == 1
    assert user1_docs[0].id == doc1.id

    user2_docs = repo.list_by_user(user2.id)
    assert len(user2_docs) == 1
    assert user2_docs[0].id == doc2.id

    # Status updates
    updated = repo.update_status(user1.id, doc1.id, "extracting", 25)
    assert updated.status == "extracting"
    assert updated.progress == 25

    # User2 cannot update user1's document
    updated = repo.update_status(user2.id, doc1.id, "failed")
    assert updated is None

    # Delete isolation
    deleted = repo.delete(user2.id, doc1.id)
    assert deleted is False

    deleted = repo.delete(user1.id, doc1.id)
    assert deleted is True
    assert repo.get_by_id(user1.id, doc1.id) is None


def test_chunk_repository_user_isolation(db_session):
    user1 = UserRepository(db_session).create("user1@test.com")
    user2 = UserRepository(db_session).create("user2@test.com")
    doc_repo = DocumentRepository(db_session)
    chunk_repo = ChunkRepository(db_session)

    doc1 = doc_repo.create(user1.id, "doc1.pdf", 1024, "local", "user1/doc1.pdf")

    # Create chunks for user1's document
    chunks = [
        Chunk(
            id=f"{doc1.id}-p1-c0",
            user_id=user1.id,
            document_id=doc1.id,
            page_number=1,
            chunk_index_on_page=0,
            chunk_index_global=0,
            text="Chunk 1",
        ),
        Chunk(
            id=f"{doc1.id}-p1-c1",
            user_id=user1.id,
            document_id=doc1.id,
            page_number=1,
            chunk_index_on_page=1,
            chunk_index_global=1,
            text="Chunk 2",
        ),
    ]
    chunk_repo.create_batch(chunks)

    # User1 can see chunks
    user1_chunks = chunk_repo.get_by_document(user1.id, doc1.id)
    assert len(user1_chunks) == 2

    # User2 cannot see user1's chunks
    user2_chunks = chunk_repo.get_by_document(user2.id, doc1.id)
    assert len(user2_chunks) == 0

    # Delete by document
    deleted = chunk_repo.delete_by_document(user1.id, doc1.id)
    assert deleted == 2
    assert len(chunk_repo.get_by_document(user1.id, doc1.id)) == 0


def test_conversation_repository_user_isolation(db_session):
    user1 = UserRepository(db_session).create("user1@test.com")
    user2 = UserRepository(db_session).create("user2@test.com")
    repo = ConversationRepository(db_session)

    conv1 = repo.create(user1.id, "User 1 Conversation", "selected")
    conv2 = repo.create(user2.id, "User 2 Conversation", "all")

    # User1 sees only their conversation
    user1_convs = repo.list_by_user(user1.id)
    assert len(user1_convs) == 1
    assert user1_convs[0].id == conv1.id

    # User2 sees only their conversation
    user2_convs = repo.list_by_user(user2.id)
    assert len(user2_convs) == 1
    assert user2_convs[0].id == conv2.id

    # Cross-user access returns None
    assert repo.get_by_id(user1.id, conv2.id) is None
    assert repo.get_by_id(user2.id, conv1.id) is None

    # Update title isolation
    updated = repo.update_title(user1.id, conv1.id, "Updated Title")
    assert updated.title == "Updated Title"

    updated = repo.update_title(user2.id, conv1.id, "Hacked")
    assert updated is None

    # Document linking
    doc1 = DocumentRepository(db_session).create(user1.id, "doc1.pdf", 1024, "local", "user1/doc1.pdf")
    repo.add_documents(user1.id, conv1.id, [doc1.id])
    linked = repo.get_document_ids(user1.id, conv1.id)
    assert doc1.id in linked

    # User2 cannot link documents to user1's conversation
    result = repo.add_documents(user2.id, conv1.id, [doc1.id])
    assert result is False

    # Delete isolation
    deleted = repo.delete(user2.id, conv1.id)
    assert deleted is False

    deleted = repo.delete(user1.id, conv1.id)
    assert deleted is True
    assert repo.get_by_id(user1.id, conv1.id) is None


def test_message_repository_user_isolation(db_session):
    user1 = UserRepository(db_session).create("user1@test.com")
    user2 = UserRepository(db_session).create("user2@test.com")
    conv_repo = ConversationRepository(db_session)
    msg_repo = MessageRepository(db_session)

    conv1 = conv_repo.create(user1.id)
    conv2 = conv_repo.create(user2.id)

    # Create messages
    msg1 = msg_repo.create_user_message(user1.id, conv1.id, "Hello from user1")
    msg2 = msg_repo.create_user_message(user2.id, conv2.id, "Hello from user2")

    # Isolation
    user1_msgs = msg_repo.get_by_conversation(user1.id, conv1.id)
    assert len(user1_msgs) == 1
    assert user1_msgs[0].content == "Hello from user1"

    user2_msgs = msg_repo.get_by_conversation(user2.id, conv1.id)
    assert len(user2_msgs) == 0

    # Assistant messages
    asst1 = msg_repo.create_assistant_message(
        user1.id, conv1.id, "Hi there!", evidence="sufficient", llm_provider="groq", llm_model="openai/gpt-oss-120b"
    )
    assert asst1.role == "assistant"
    assert asst1.evidence == "sufficient"


def test_idempotency_claim_workflow(db_session):
    user1 = UserRepository(db_session).create("user1@test.com")
    conv_repo = ConversationRepository(db_session)
    msg_repo = MessageRepository(db_session)

    conv1 = conv_repo.create(user1.id)
    idem_key = "test-idem-key-123"
    payload_hash = "hash-abc"

    # First claim - creates new claim
    msg, is_new = msg_repo.claim_request(user1.id, conv1.id, idem_key, payload_hash, "token-1", 180)
    assert is_new is True
    assert msg.claim_status == "processing"
    assert msg.claim_token == "token-1"

    # Second claim with same key - returns existing (in progress)
    msg2, is_new = msg_repo.claim_request(user1.id, conv1.id, idem_key, payload_hash, "token-2", 180)
    assert is_new is False
    assert msg2.id == msg.id
    assert msg2.claim_token == "token-1"  # Original token preserved

    # Claim with different payload hash - returns None (conflict)
    msg3, is_new = msg_repo.claim_request(user1.id, conv1.id, idem_key, "different-hash", "token-3", 180)
    assert msg3 is None
    assert is_new is False

    # Complete claim
    assistant = msg_repo.complete_claim(
        user1.id, conv1.id, idem_key, "token-1",
        "Assistant response", "sufficient", "groq", "openai/gpt-oss-120b"
    )
    assert assistant is not None
    assert assistant.content == "Assistant response"

    # Complete again - should fail (different token)
    assistant2 = msg_repo.complete_claim(
        user1.id, conv1.id, idem_key, "wrong-token",
        "Another response", "sufficient", "groq", "openai/gpt-oss-120b"
    )
    assert assistant2 is None

    # Claim again after completion - returns completed (is_new=False)
    msg4, is_new = msg_repo.claim_request(user1.id, conv1.id, idem_key, payload_hash, "token-4", 180)
    assert is_new is False
    assert msg4.claim_status == "completed"


def test_fk_cascade_user_delete(db_session):
    """Verify CASCADE DELETE on user removes all related data."""
    user_repo = UserRepository(db_session)
    doc_repo = DocumentRepository(db_session)
    conv_repo = ConversationRepository(db_session)
    msg_repo = MessageRepository(db_session)
    settings_repo = WorkspaceSettingsRepository(db_session)

    user = user_repo.create("cascade@test.com", "Cascade User")

    # Create related data
    doc = doc_repo.create(user.id, "test.pdf", 1024, "local", "user/test.pdf")
    conv = conv_repo.create(user.id, "Test Conversation")
    msg_repo.create_user_message(user.id, conv.id, "Hello")
    settings_repo.upsert(user.id, display_name="Cascade User")

    # Verify all exist
    assert doc_repo.get_by_id(user.id, doc.id) is not None
    assert conv_repo.get_by_id(user.id, conv.id) is not None
    assert len(msg_repo.get_by_conversation(user.id, conv.id)) == 1
    assert settings_repo.get_by_user_id(user.id) is not None

    # Delete user (simulates CASCADE)
    db_session.delete(user)
    db_session.flush()

    # All related data should be gone
    assert doc_repo.get_by_id(user.id, doc.id) is None
    assert conv_repo.get_by_id(user.id, conv.id) is None
    assert settings_repo.get_by_user_id(user.id) is None


def test_unique_constraints(db_session):
    """Verify unique constraints are enforced."""
    user_repo = UserRepository(db_session)

    # Unique email
    user_repo.create("unique@test.com")
    with pytest.raises(Exception):  # IntegrityError
        user_repo.create("unique@test.com")
        db_session.flush()

    db_session.rollback()

    # Unique idempotency key per conversation
    conv_repo = ConversationRepository(db_session)
    user = user_repo.create("unique2@test.com")
    conv = conv_repo.create(user.id)

    msg_repo = MessageRepository(db_session)
    msg_repo.create_user_message(user.id, conv.id, "First", idempotency_key="same-key", payload_hash="hash1")

    with pytest.raises(Exception):  # IntegrityError
        msg_repo.create_user_message(user.id, conv.id, "Second", idempotency_key="same-key", payload_hash="hash2")
        db_session.flush()


def test_settings_persistence_and_isolation(db_session):
    """Verify WorkspaceSettings persists and is isolated per user."""
    user1 = UserRepository(db_session).create("settings1@test.com")
    user2 = UserRepository(db_session).create("settings2@test.com")
    repo = WorkspaceSettingsRepository(db_session)

    # User1 settings
    repo.upsert(user1.id, display_name="User One", workspace_name="WS1", provider="Groq", top_k=20)

    # User2 settings
    repo.upsert(user2.id, display_name="User Two", workspace_name="WS2", provider="Groq", top_k=5)

    # Retrieve and verify isolation
    s1 = repo.get_by_user_id(user1.id)
    assert s1.display_name == "User One"
    assert s1.workspace_name == "WS1"
    assert s1.provider == "Groq"
    assert s1.top_k == 20

    s2 = repo.get_by_user_id(user2.id)
    assert s2.display_name == "User Two"
    assert s2.workspace_name == "WS2"
    assert s2.provider == "Groq"
    assert s2.top_k == 5

    # Cross-user access returns different user_id
    assert repo.get_by_user_id(user1.id).user_id != s2.user_id


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
