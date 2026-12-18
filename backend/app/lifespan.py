from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

from app.config import GEMINI_CHROMA_COLLECTION, Settings, get_settings
from app.rag.embeddings import create_embedding_model


class ModelState:
    embeddings: Any = None
    chroma_client: Any = None
    loaded: bool = False


_model_state = ModelState()


def get_model_state() -> ModelState:
    return _model_state


def load_embeddings(settings: Settings):
    if _model_state.embeddings is None:
        _model_state.embeddings = create_embedding_model(settings)


def init_chroma(settings: Settings):
    from langchain_chroma import Chroma

    if _model_state.embeddings is None:
        load_embeddings(settings)

    if _model_state.chroma_client is None:
        _model_state.chroma_client = Chroma(
            collection_name=GEMINI_CHROMA_COLLECTION,
            collection_metadata={"hnsw:space": "cosine"},
            embedding_function=_model_state.embeddings,
            persist_directory=settings.chroma_persist_dir,
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    ensure_data_dirs(settings)

    if settings.is_local:
        app.state.default_user_ready = True
    else:
        app.state.default_user_ready = False

    load_embeddings(settings)
    init_chroma(settings)

    _model_state.loaded = True

    yield

    _model_state.loaded = False
    _model_state.embeddings = None
    _model_state.chroma_client = None


def ensure_data_dirs(settings: Settings) -> None:
    from pathlib import Path

    Path(settings.chroma_persist_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.hf_home).mkdir(parents=True, exist_ok=True)
    Path(settings.storage_local_dir).mkdir(parents=True, exist_ok=True)

    if settings.database_url.startswith("sqlite:///"):
        db_path = settings.database_url.replace("sqlite:///", "")
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
