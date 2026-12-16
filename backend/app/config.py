from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["local", "production"] = "local"
    default_user_email: str = "demo@knowflow.local"
    frontend_origin: str = "http://localhost:3000"

    database_url: str = "sqlite:///./data/app.db"
    migration_database_url: str = "sqlite:///./data/app.db"

    chroma_persist_dir: str = "./data/chroma"
    hf_home: str = "./data/hf-cache"

    storage_backend: Literal["local", "r2"] = "local"
    storage_local_dir: str = "./data/uploads"

    r2_endpoint_url: str = ""
    r2_bucket: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""

    gemini_api_key: str = ""
    gemini_model: str = "gemini-1.5-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.1-8b-instant"

    ollama_enabled: bool = False
    ollama_model: str = "eduai-finetuned:latest"
    ollama_base_url: str = "http://localhost:11434"

    idempotency_lease_seconds: int = 180
    idempotency_generation_timeout_seconds: int = 60

    max_upload_mb: int = 25

    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    reranker_model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_local(self) -> bool:
        return self.app_env == "local"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def resolve_database_url(self) -> str:
        if self.is_production and self.database_url.startswith("sqlite"):
            raise RuntimeError("SQLite not allowed in production; set DATABASE_URL to Neon pooled URL")
        return self.database_url

    def resolve_migration_database_url(self) -> str:
        if self.is_production and self.migration_database_url.startswith("sqlite"):
            raise RuntimeError("SQLite not allowed for migrations in production; set MIGRATION_DATABASE_URL to Neon direct URL")
        return self.migration_database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()


def ensure_data_dirs(settings: Settings) -> None:
    Path(settings.chroma_persist_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.hf_home).mkdir(parents=True, exist_ok=True)
    Path(settings.storage_local_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.database_url.replace("sqlite:///", "").replace("sqlite://", "")).parent.mkdir(parents=True, exist_ok=True)
