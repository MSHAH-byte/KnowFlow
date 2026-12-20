import os
import sys
import tempfile
from pathlib import Path
from typing import Generator

import pytest
from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))

from database_safety import (
    clear_test_chroma_state,
    sqlite_url_for_path,
    validate_chroma_test_persist_directory,
    validate_postgres_test_database_connection,
    validate_postgres_test_database_url,
    resolve_verified_pytest_temp_root,
    validate_sqlite_test_database_url,
    validate_sqlite_test_session_target,
)

TEST_DATA_ROOT = Path(tempfile.mkdtemp(prefix="knowflow-backend-tests-")).resolve()
VERIFIED_PYTEST_TEMP_ROOT: Path | None = None
TEST_DATABASE_URL = sqlite_url_for_path(TEST_DATA_ROOT / "test.db")
TEST_CHROMA_DIRECTORY = TEST_DATA_ROOT / "chroma"
TEST_HF_DIRECTORY = TEST_DATA_ROOT / "hf"
TEST_UPLOAD_DIRECTORY = TEST_DATA_ROOT / "uploads"

if os.environ.get("KNOWFLOW_TEST_DATABASE_URL"):
    validate_postgres_test_database_url(os.environ["KNOWFLOW_TEST_DATABASE_URL"])

for name, value in {
    "APP_ENV": "local",
    "RENDER": "false",
    "DATABASE_URL": TEST_DATABASE_URL,
    "MIGRATION_DATABASE_URL": TEST_DATABASE_URL,
    "CHROMA_PERSIST_DIR": str(TEST_CHROMA_DIRECTORY),
    "HF_HOME": str(TEST_HF_DIRECTORY),
    "STORAGE_LOCAL_DIR": str(TEST_UPLOAD_DIRECTORY),
    "FRONTEND_ORIGIN": "http://localhost:3000",
    "DEFAULT_USER_EMAIL": "demo@knowflow.local",
    "GROQ_API_KEY": "",
    "OLLAMA_ENABLED": "false",
}.items():
    os.environ[name] = value

TEST_CHROMA_DIRECTORY.mkdir()


@pytest.fixture(scope="session", autouse=True)
def create_test_db(tmp_path_factory):
    global VERIFIED_PYTEST_TEMP_ROOT

    VERIFIED_PYTEST_TEMP_ROOT = resolve_verified_pytest_temp_root(
        tmp_path_factory.getbasetemp()
    )

    from app.db.models import Base
    from app.config import get_settings
    from app.db.session import get_engine

    settings = get_settings()
    database_url = settings.resolve_database_url()
    validate_sqlite_test_database_url(database_url, TEST_DATA_ROOT)
    engine = get_engine()
    if engine.url != make_url(database_url):
        raise RuntimeError(
            "Application test engine does not match the approved test database"
        )

    def validate_before_mutation(session, _flush_context=None, _instances=None):
        _ = _flush_context, _instances
        session_validator = session.info.get("test_database_safety_validator")
        bind = session.get_bind()
        bound_engine = getattr(bind, "engine", bind)
        bound_url = bound_engine.url.render_as_string(hide_password=False)
        bound_parsed = make_url(bound_url)
        if bound_parsed.get_backend_name() == "sqlite":
            if bound_parsed == make_url(TEST_DATABASE_URL):
                validate_sqlite_test_database_url(bound_url, TEST_DATA_ROOT)
            else:
                approved_url = session.info.get("approved_sqlite_database_url")
                approved_directory = session.info.get("approved_sqlite_directory")
                if (
                    not isinstance(approved_url, str)
                    or not isinstance(approved_directory, Path)
                    or VERIFIED_PYTEST_TEMP_ROOT is None
                ):
                    raise RuntimeError(
                        "SQLite test database is outside an approved test directory"
                    )
                try:
                    approved_directory.resolve().relative_to(
                        VERIFIED_PYTEST_TEMP_ROOT
                    )
                except ValueError:
                    raise RuntimeError(
                        "SQLite test database is outside an approved test directory"
                    ) from None
                validate_sqlite_test_session_target(
                    session,
                    approved_url,
                    approved_directory,
                )
            if session_validator is not None:
                session_validator(session)
            return

        if bound_parsed.get_backend_name() == "postgresql":
            expected_url = os.environ.get("KNOWFLOW_TEST_DATABASE_URL")
            if not expected_url or make_url(expected_url) != bound_parsed:
                raise RuntimeError(
                    "Test session is not bound to the explicit PostgreSQL test database"
                )
            validate_postgres_test_database_url(expected_url)
            if session_validator is not None:
                session_validator(session)
            else:
                validate_postgres_test_database_connection(
                    bound_engine,
                    expected_url,
                )
            return

        raise RuntimeError("Test session is bound to an unapproved database")

    schema_created = False
    guarded_events = []
    try:
        validate_sqlite_test_database_url(database_url, TEST_DATA_ROOT)
        Base.metadata.create_all(engine)
        schema_created = True
        event.listen(
            Session,
            "before_commit",
            validate_before_mutation,
            propagate=True,
        )
        guarded_events.append("before_commit")
        event.listen(
            Session,
            "before_flush",
            validate_before_mutation,
            propagate=True,
        )
        guarded_events.append("before_flush")
        yield
    finally:
        for event_name in guarded_events:
            event.remove(Session, event_name, validate_before_mutation)
        if schema_created:
            final_url = settings.resolve_database_url()
            validate_sqlite_test_database_url(final_url, TEST_DATA_ROOT)
            validate_sqlite_test_database_url(
                engine.url.render_as_string(hide_password=False),
                TEST_DATA_ROOT,
            )
            if make_url(final_url) != engine.url:
                raise RuntimeError(
                    "Application test engine does not match the approved test database"
                )
            Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture(autouse=True)
def isolate_test_chroma(monkeypatch):
    import langchain_chroma
    from app.lifespan import get_model_state

    model_state = get_model_state()
    clear_test_chroma_state(model_state)

    chroma_class = langchain_chroma.Chroma

    def create_isolated_chroma(*args, **kwargs):
        validate_chroma_test_persist_directory(
            kwargs.get("persist_directory"),
            TEST_CHROMA_DIRECTORY,
        )
        return chroma_class(*args, **kwargs)

    monkeypatch.setattr(langchain_chroma, "Chroma", create_isolated_chroma)
    yield

    clear_test_chroma_state(model_state)


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """Provide a database session for each test."""
    from app.config import get_settings
    from app.db.session import get_session_factory

    settings = get_settings()
    validate_sqlite_test_database_url(
        settings.resolve_database_url(),
        TEST_DATA_ROOT,
    )
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.rollback()
        db.close()
