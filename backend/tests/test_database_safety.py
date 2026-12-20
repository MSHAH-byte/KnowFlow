from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.models import User
from database_safety import (
    clear_test_chroma_state,
    resolve_verified_pytest_temp_root,
    sqlite_url_for_path,
    validate_chroma_test_persist_directory,
    validate_postgres_test_database_url,
    validate_sqlite_test_database_url,
)


POSTGRES_TEST_APPROVAL = "I_UNDERSTAND_TEST_WRITES_ARE_PERSISTENT"


def test_cached_chroma_model_state_is_cleared():
    model_state = SimpleNamespace(
        embeddings=object(),
        chroma_client=object(),
        loaded=True,
    )

    clear_test_chroma_state(model_state)

    assert model_state.embeddings is None
    assert model_state.chroma_client is None
    assert model_state.loaded is False


def test_sqlite_test_url_must_be_inside_approved_directory(tmp_path):
    database_url = sqlite_url_for_path(tmp_path / "test.db")
    validate_sqlite_test_database_url(database_url, tmp_path)

    outside_url = sqlite_url_for_path(tmp_path.parent / "test.db")
    with pytest.raises(RuntimeError, match="approved test directory"):
        validate_sqlite_test_database_url(outside_url, tmp_path)


def test_chroma_test_directory_must_match_approved_directory(tmp_path):
    validate_chroma_test_persist_directory(tmp_path, tmp_path)

    with pytest.raises(RuntimeError, match="approved temporary directory"):
        validate_chroma_test_persist_directory(tmp_path.parent, tmp_path)


def test_pytest_temp_root_must_be_inside_system_temporary_directory(tmp_path):
    assert resolve_verified_pytest_temp_root(tmp_path) == tmp_path.resolve()

    with pytest.raises(RuntimeError, match="system temporary directory"):
        resolve_verified_pytest_temp_root(Path.cwd())


def test_postgres_test_url_requires_explicit_approval_and_app_targets(monkeypatch):
    test_url = "postgresql+psycopg://localhost/knowflow_test"
    targets = (
        "postgresql+psycopg://localhost/knowflow_dev",
        "postgresql+psycopg://localhost/knowflow_migrations",
    )

    monkeypatch.setenv("DATABASE_URL", targets[0])
    monkeypatch.setenv("MIGRATION_DATABASE_URL", targets[1])
    monkeypatch.delenv("KNOWFLOW_ALLOW_POSTGRES_TEST_DATABASE", raising=False)
    with pytest.raises(RuntimeError, match="explicit isolated-target approval"):
        validate_postgres_test_database_url(test_url)
    monkeypatch.delenv("DATABASE_URL")
    with pytest.raises(RuntimeError, match="explicit isolated-target approval"):
        validate_postgres_test_database_url(test_url)
    monkeypatch.setenv("DATABASE_URL", targets[0])

    monkeypatch.setenv(
        "KNOWFLOW_ALLOW_POSTGRES_TEST_DATABASE",
        POSTGRES_TEST_APPROVAL,
    )
    validate_postgres_test_database_url(test_url)


def test_postgres_test_url_accepts_explicit_isolated_target(monkeypatch):
    monkeypatch.setenv(
        "KNOWFLOW_ALLOW_POSTGRES_TEST_DATABASE",
        POSTGRES_TEST_APPROVAL,
    )
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://localhost/knowflow_dev",
    )
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        "postgresql+psycopg://localhost/knowflow_migrations",
    )

    validate_postgres_test_database_url(
        "postgresql+psycopg://localhost/knowflow_test"
    )


def test_postgres_test_url_rejects_application_database_target(monkeypatch):
    monkeypatch.setenv(
        "KNOWFLOW_ALLOW_POSTGRES_TEST_DATABASE",
        POSTGRES_TEST_APPROVAL,
    )
    test_url = "postgresql+psycopg://localhost/knowflow_test"

    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://localhost/knowflow_dev",
    )
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        "postgresql+psycopg://localhost/knowflow_migrations",
    )
    validate_postgres_test_database_url(test_url)
    monkeypatch.setenv("DATABASE_URL", test_url)
    with pytest.raises(RuntimeError, match="matches an application database target"):
        validate_postgres_test_database_url(test_url)


def test_postgres_target_validation_reads_effective_environment_each_time(monkeypatch):
    monkeypatch.setenv(
        "KNOWFLOW_ALLOW_POSTGRES_TEST_DATABASE",
        POSTGRES_TEST_APPROVAL,
    )
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://localhost/knowflow_dev",
    )
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        "postgresql+psycopg://localhost/knowflow_migrations",
    )
    test_url = "postgresql+psycopg://localhost/knowflow_test"
    validate_postgres_test_database_url(test_url)

    monkeypatch.setenv("MIGRATION_DATABASE_URL", test_url)
    with pytest.raises(RuntimeError, match="matches an application database target"):
        validate_postgres_test_database_url(test_url)


@pytest.mark.parametrize(
    "test_url",
    [
        "postgresql+psycopg://localhost/knowflow_production_test",
        "postgresql+psycopg://localhost/knowflowproduction_test",
        "postgresql+psycopg://localhost/knowflow_dev",
        "postgresql+psycopg://db-test.neon.tech/knowflow_test",
        "postgresql+psycopg://remote-test.example/knowflow_test",
    ],
)
def test_postgres_test_url_rejects_unsafe_targets(monkeypatch, test_url):
    monkeypatch.setenv(
        "KNOWFLOW_ALLOW_POSTGRES_TEST_DATABASE",
        POSTGRES_TEST_APPROVAL,
    )
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://localhost/knowflow_dev",
    )
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        "postgresql+psycopg://localhost/knowflow_migrations",
    )

    with pytest.raises(RuntimeError):
        validate_postgres_test_database_url(test_url)


def test_session_subclass_commit_rejects_unapproved_bound_database(tmp_path):
    outside_database = tmp_path / "unapproved-test-session.db"
    engine = create_engine(sqlite_url_for_path(outside_database))

    class TestSessionSubclass(Session):
        pass

    session = TestSessionSubclass(bind=engine)
    try:
        with pytest.raises(RuntimeError, match="approved test directory"):
            session.commit()
    finally:
        session.close()
        engine.dispose()


def test_session_subclass_flush_rejects_unapproved_bound_database(tmp_path):
    outside_database = tmp_path / "unapproved-test-flush.db"
    engine = create_engine(sqlite_url_for_path(outside_database))

    class TestSessionSubclass(Session):
        pass

    session = TestSessionSubclass(bind=engine)
    session.add(User(email=f"{uuid4()}@safety.invalid", display_name="Test"))
    try:
        with pytest.raises(RuntimeError, match="approved test directory"):
            session.flush()
    finally:
        session.close()
        engine.dispose()
