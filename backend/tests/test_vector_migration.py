from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Base, Document
from app.db.repositories import DocumentRepository, UserRepository
from app.services import vector_migration
from database_safety import (
    sqlite_url_for_path,
    validate_sqlite_test_database_url,
    validate_sqlite_test_session_target,
)


def test_gemini_reindex_is_non_destructive_and_reports_missing_originals(
    tmp_path,
    monkeypatch,
):
    database_url = sqlite_url_for_path(tmp_path / "reindex.sqlite")
    validate_sqlite_test_database_url(database_url, tmp_path)
    engine = create_engine(database_url)
    validate_sqlite_test_database_url(database_url, tmp_path)
    if engine.url != make_url(database_url):
        raise RuntimeError(
            "Vector migration test engine does not match its approved target"
        )
    Base.metadata.create_all(engine)

    def validate_session_target(session):
        validate_sqlite_test_session_target(session, database_url, tmp_path)

    with Session(
        engine,
        info={
            "test_database_safety_validator": validate_session_target,
            "approved_sqlite_database_url": database_url,
            "approved_sqlite_directory": tmp_path,
        },
    ) as db:
        user = UserRepository(db).create(
            f"{uuid4()}@migration.example",
            "Migration User",
        )
        repository = DocumentRepository(db)
        available = repository.create(
            user.id,
            "available.pdf",
            20,
            "local",
            "available.pdf",
        )
        available.status = "indexed"
        missing = repository.create(
            user.id,
            "missing.pdf",
            20,
            "local",
            "missing.pdf",
        )
        missing.status = "indexed"
        waiting = repository.create(
            user.id,
            "waiting.pdf",
            20,
            "local",
            "waiting.pdf",
        )
        validate_sqlite_test_database_url(database_url, tmp_path)
        db.commit()
        available_id = available.id
        missing_id = missing.id
        waiting_id = waiting.id

        class FakeStorage:
            def get(self, storage_key):
                if storage_key == "missing.pdf":
                    raise FileNotFoundError(storage_key)
                return b"%PDF-1.4 stored source"

        monkeypatch.setattr(
            vector_migration,
            "get_storage_backend",
            lambda settings: FakeStorage(),
        )
        pipeline_calls = []
        monkeypatch.setattr(
            vector_migration,
            "process_document_pipeline",
            lambda **kwargs: pipeline_calls.append(kwargs),
        )
        settings = Settings(_env_file=None)

        dry_run = vector_migration.reindex_indexed_documents(
            db,
            settings,
            execute=False,
        )
        assert dry_run.indexed_documents == 2
        assert dry_run.available_originals == 1
        assert dry_run.reindexed_documents == 0
        assert dry_run.unavailable_documents == [
            {"id": str(missing_id), "name": "missing.pdf"}
        ]
        assert pipeline_calls == []

        executed = vector_migration.reindex_indexed_documents(
            db,
            settings,
            execute=True,
        )
        assert executed.reindexed_documents == 1
        assert len(pipeline_calls) == 1
        assert pipeline_calls[0]["document_id"] == str(available_id)
        assert pipeline_calls[0]["user_id"] == str(user.id)
        assert pipeline_calls[0]["content_sha256"]
        assert pipeline_calls[0]["settings"] is settings

        statuses = dict(
            db.execute(select(Document.id, Document.status)).all()
        )
        assert statuses == {
            available_id: "indexed",
            missing_id: "indexed",
            waiting_id: "waiting",
        }

    engine.dispose()
