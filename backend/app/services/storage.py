from abc import ABC, abstractmethod
from typing import BinaryIO
from uuid import UUID

from app.config import Settings, get_settings


class StorageBackend(ABC):
    @abstractmethod
    def save(self, user_id: UUID, document_id: UUID, content: BinaryIO) -> str:
        """Save document content and return storage key."""
        pass

    @abstractmethod
    def get(self, storage_key: str) -> bytes:
        """Retrieve document content by storage key."""
        pass

    @abstractmethod
    def delete(self, storage_key: str) -> bool:
        """Delete document content by storage key."""
        pass


class LocalStorage(StorageBackend):
    def __init__(self, settings: Settings):
        self.base_dir = settings.storage_local_dir

    def _resolve_path(self, storage_key: str):
        from pathlib import Path
        return Path(self.base_dir) / storage_key

    def save(self, user_id: UUID, document_id: UUID, content: BinaryIO) -> str:
        from pathlib import Path
        storage_key = f"users/{user_id}/documents/{document_id}.pdf"
        path = Path(self.base_dir) / storage_key
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            f.write(content.read())
        return storage_key

    def get(self, storage_key: str) -> bytes:
        from pathlib import Path
        path = Path(self.base_dir) / storage_key
        if not path.exists():
            raise FileNotFoundError(f"Storage key not found: {storage_key}")
        return path.read_bytes()

    def delete(self, storage_key: str) -> bool:
        from pathlib import Path
        path = Path(self.base_dir) / storage_key
        if path.exists():
            path.unlink()
            return True
        return False


class R2Storage(StorageBackend):
    def __init__(self, settings: Settings):
        import boto3
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.r2_endpoint_url,
            aws_access_key_id=settings.r2_access_key_id,
            aws_secret_access_key=settings.r2_secret_access_key,
        )
        self.bucket = settings.r2_bucket

    def save(self, user_id: UUID, document_id: UUID, content: BinaryIO) -> str:
        storage_key = f"users/{user_id}/documents/{document_id}.pdf"
        self.client.upload_fileobj(content, self.bucket, storage_key)
        return storage_key

    def get(self, storage_key: str) -> bytes:
        import io
        buffer = io.BytesIO()
        self.client.download_fileobj(self.bucket, storage_key, buffer)
        return buffer.getvalue()

    def delete(self, storage_key: str) -> bool:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=storage_key)
            return True
        except Exception:
            return False


def get_storage_backend(settings: Settings = None) -> StorageBackend:
    if settings is None:
        settings = get_settings()
    if settings.storage_backend == "r2":
        return R2Storage(settings)
    return LocalStorage(settings)
