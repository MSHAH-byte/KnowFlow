import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parent.parent))

# Create test data directories
test_data_dir = Path(__file__).parent.parent / "data"
test_data_dir.mkdir(parents=True, exist_ok=True)
(test_data_dir / "test_chroma").mkdir(parents=True, exist_ok=True)
(test_data_dir / "test_hf").mkdir(parents=True, exist_ok=True)
(test_data_dir / "test_uploads").mkdir(parents=True, exist_ok=True)

os.environ.setdefault("APP_ENV", "local")
os.environ.setdefault("DATABASE_URL", "sqlite:///./data/test.db")
os.environ.setdefault("MIGRATION_DATABASE_URL", "sqlite:///./data/test.db")
os.environ.setdefault("CHROMA_PERSIST_DIR", "./data/test_chroma")
os.environ.setdefault("HF_HOME", "./data/test_hf")
os.environ.setdefault("STORAGE_LOCAL_DIR", "./data/test_uploads")
os.environ.setdefault("FRONTEND_ORIGIN", "http://localhost:3000")
os.environ.setdefault("DEFAULT_USER_EMAIL", "demo@knowflow.local")
os.environ.setdefault("GEMINI_API_KEY", "")
os.environ.setdefault("GROQ_API_KEY", "")
os.environ.setdefault("OLLAMA_ENABLED", "false")


@pytest.fixture(scope="session", autouse=True)
def create_test_db():
    """Create all tables for SQLite tests."""
    from app.db.models import Base
    from app.config import get_settings

    settings = get_settings()
    engine = create_engine(
        settings.resolve_database_url(),
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def db_session() -> Session:
    """Provide a database session for each test."""
    from app.config import get_settings
    from app.db.session import get_session_factory

    settings = get_settings()
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.rollback()
        db.close()
