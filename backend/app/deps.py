from typing import Annotated, Generator
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.session import get_session_factory


def get_current_user_id(
    settings: Annotated[Settings, Depends(get_settings)],
    x_user_id: Annotated[str | None, Header(alias="X-User-ID")] = None,
) -> UUID:
    """
    Resolve the current user ID.

    In local development (APP_ENV=local), returns a deterministic UUID for the
    default user. In production, this should be replaced with real authentication.
    """
    import uuid

    if settings.is_local:
        namespace = uuid.UUID("00000000-0000-0000-0000-000000000000")
        return uuid.uuid5(namespace, settings.default_user_email)

    if x_user_id:
        try:
            return UUID(x_user_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid user identity",
            )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
    )


def get_current_user_id_optional(
    settings: Annotated[Settings, Depends(get_settings)],
    x_user_id: Annotated[str | None, Header(alias="X-User-ID")] = None,
) -> UUID | None:
    """Optional user ID resolution (for health checks)."""
    if settings.is_local:
        import uuid
        namespace = uuid.UUID("00000000-0000-0000-0000-000000000000")
        return uuid.uuid5(namespace, settings.default_user_email)

    if x_user_id:
        try:
            return UUID(x_user_id)
        except ValueError:
            return None

    return None


def require_production_auth(
    settings: Annotated[Settings, Depends(get_settings)],
    user_id: Annotated[UUID, Depends(get_current_user_id)],
) -> UUID:
    """
    Dependency that enforces production authentication.

    In production mode, data endpoints return 401 if no valid auth.
    In local mode, passes through the default user.
    """
    if settings.is_production:
        # In production without auth implementation, block data access
        # This is the security gate - public exposure waits for auth
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service unavailable: authentication not configured",
        )
    return user_id


def get_db_session() -> Generator[Session, None, None]:
    """Get database session as FastAPI dependency."""
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
