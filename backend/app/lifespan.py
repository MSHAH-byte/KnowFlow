import asyncio
from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import FastAPI

from app.config import Settings, get_settings


class ModelState:
    embeddings: Any = None
    reranker: Any = None
    chroma_client: Any = None
    loaded: bool = False


_model_state = ModelState()


def get_model_state() -> ModelState:
    return _model_state


async def load_embeddings(settings: Settings):
    from langchain_huggingface import HuggingFaceEmbeddings

    if _model_state.embeddings is None:
        _model_state.embeddings = HuggingFaceEmbeddings(
            model_name=settings.embedding_model_name,
            cache_folder=settings.hf_home,
        )


async def load_reranker(settings: Settings):
    from sentence_transformers import CrossEncoder

    if _model_state.reranker is None:
        _model_state.reranker = CrossEncoder(
            settings.reranker_model_name,
            cache_folder=settings.hf_home,
        )


async def init_chroma(settings: Settings):
    from langchain_chroma import Chroma

    if _model_state.embeddings is None:
        await load_embeddings(settings)

    if _model_state.chroma_client is None:
        _model_state.chroma_client = Chroma(
            collection_name="knowflow_docs",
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

    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, lambda: asyncio.run(load_embeddings(settings)))
    await loop.run_in_executor(None, lambda: asyncio.run(load_reranker(settings)))
    await loop.run_in_executor(None, lambda: asyncio.run(init_chroma(settings)))

    _model_state.loaded = True

    yield

    _model_state.loaded = False
    _model_state.embeddings = None
    _model_state.reranker = None
    _model_state.chroma_client = None


def ensure_data_dirs(settings: Settings) -> None:
    from pathlib import Path

    Path(settings.chroma_persist_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.hf_home).mkdir(parents=True, exist_ok=True)
    Path(settings.storage_local_dir).mkdir(parents=True, exist_ok=True)

    if settings.database_url.startswith("sqlite:///"):
        db_path = settings.database_url.replace("sqlite:///", "")
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
