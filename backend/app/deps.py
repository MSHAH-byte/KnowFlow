from datetime import datetime, timezone
from typing import Annotated, Generator
from uuid import UUID

from fastapi import Cookie, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth_security import hash_session_token
from app.config import Settings, get_settings
from app.db.repositories import AuthSessionRepository
from app.db.session import get_session_factory

SESSION_COOKIE_NAME = "knowflow_session"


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


def get_current_user_id(
    settings: Annotated[Settings, Depends(get_settings)],
    session_token: Annotated[
        str | None, Cookie(alias=SESSION_COOKIE_NAME)
    ] = None,
    db: Session = Depends(get_db_session),
) -> UUID:
    """
    Resolve the current user ID.

    In local development (APP_ENV=local), returns a deterministic UUID for the
    default user. In production, identity comes only from a valid server-side session.
    """
    import uuid

    if settings.is_local:
        namespace = uuid.UUID("00000000-0000-0000-0000-000000000000")
        return uuid.uuid5(namespace, settings.default_user_email)

    auth_session = _get_auth_session(db, session_token)
    if auth_session is None:
        raise _unauthorized()
    return auth_session.user_id


def get_current_user_id_optional(
    settings: Annotated[Settings, Depends(get_settings)],
) -> UUID | None:
    """Health checks are public and do not resolve or trust an identity."""
    if settings.is_local:
        import uuid
        namespace = uuid.UUID("00000000-0000-0000-0000-000000000000")
        return uuid.uuid5(namespace, settings.default_user_email)
    return None


def require_production_auth(
    settings: Annotated[Settings, Depends(get_settings)],
    user_id: Annotated[UUID, Depends(get_current_user_id)],
    request: Request,
) -> UUID:
    """Enforce authenticated identity and same-origin CSRF checks in production."""
    if settings.is_production and request.method not in {"GET", "HEAD", "OPTIONS"}:
        require_same_origin(request, settings)
    return user_id


def require_same_origin(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    if settings.is_production:
        origin = request.headers.get("origin")
        if origin != settings.frontend_origin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid request origin",
            )


def _get_auth_session(db: Session, session_token: str | None):
    if not session_token:
        return None
    return AuthSessionRepository(db).get_active(
        hash_session_token(session_token),
        datetime.now(timezone.utc),
    )


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
        headers={"WWW-Authenticate": "Cookie"},
    )
