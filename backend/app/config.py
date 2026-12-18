from functools import lru_cache
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from app.auth_security import is_valid_password_hash
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


GEMINI_EMBEDDING_MODEL = "gemini-embedding-001"
GEMINI_CHROMA_COLLECTION = "knowflow_docs_gemini_embedding_001"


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

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    google_api_key: str = ""

    owner_email: str = ""
    owner_password_hash: str = ""
    auth_session_ttl_seconds: int = Field(default=86400, ge=300, le=2592000)

    ollama_enabled: bool = False
    ollama_model: str = "eduai-finetuned:latest"
    ollama_base_url: str = "http://localhost:11434"

    @model_validator(mode="after")
    def validate_deployment_environment(self):
        on_render = os.getenv("RENDER", "").lower() == "true"
        if on_render and not self.is_production:
            raise ValueError("APP_ENV must be production on Render")

        if self.is_production:
            try:
                self.resolve_database_url()
                self.resolve_migration_database_url()
            except RuntimeError as exc:
                raise ValueError(str(exc)) from exc
            owner_email_configured = bool(self.owner_email.strip())
            owner_hash_configured = bool(self.owner_password_hash.strip())
            if owner_email_configured != owner_hash_configured:
                raise ValueError(
                    "OWNER_EMAIL and OWNER_PASSWORD_HASH must be configured together"
                )
            if owner_hash_configured and not is_valid_password_hash(
                self.owner_password_hash
            ):
                raise ValueError("OWNER_PASSWORD_HASH must be a supported scrypt hash")
            if not self.google_api_key.strip():
                raise ValueError("GOOGLE_API_KEY is required in production")
            if not self.groq_api_key.strip():
                raise ValueError("GROQ_API_KEY is required in production")
            if self.ollama_enabled:
                raise ValueError("OLLAMA_ENABLED must be false in production")
            origin = urlsplit(self.frontend_origin)
            if (
                origin.scheme != "https"
                or not origin.netloc
                or origin.path
                or origin.query
                or origin.fragment
                or origin.username
                or origin.password
            ):
                raise ValueError("FRONTEND_ORIGIN must be an HTTPS origin without a path")
        return self

    idempotency_lease_seconds: int = 180
    idempotency_generation_timeout_seconds: int = 60
    evidence_min_relevance: float = 0.35
    evidence_sufficient_relevance: float = 0.65

    max_upload_mb: int = 25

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
