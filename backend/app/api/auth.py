import hmac
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.models import User
from app.auth_security import (
    hash_session_token,
    new_session_token,
    verify_password,
)
from app.config import Settings, get_settings
from app.db.repositories import (
    AuthSessionRepository,
    UserRepository,
    WorkspaceSettingsRepository,
)
from app.deps import (
    SESSION_COOKIE_NAME,
    get_current_user_id,
    get_db_session,
    require_same_origin,
)


router = APIRouter(prefix="/auth", tags=["authentication"])


class OwnerLogin(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class AuthenticatedOwner(BaseModel):
    email: str


@router.post("/login", response_model=AuthenticatedOwner)
async def login(
    payload: OwnerLogin,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db_session)],
    _: Annotated[None, Depends(require_same_origin)],
) -> AuthenticatedOwner:
    email_matches = hmac.compare_digest(
        payload.email.strip().casefold().encode("utf-8"),
        settings.owner_email.strip().casefold().encode("utf-8"),
    )
    password_matches = verify_password(
        payload.password,
        settings.owner_password_hash,
    )
    if not email_matches or not password_matches:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    owner_email = settings.owner_email.strip().casefold()
    display_name = owner_email.split("@", 1)[0]
    owner = UserRepository(db).get_or_create_default(
        owner_email,
        display_name=display_name,
    )
    workspace_settings = WorkspaceSettingsRepository(db)
    if workspace_settings.get_by_user_id(owner.id) is None:
        workspace_settings.upsert(
            user_id=owner.id,
            display_name=display_name,
            email=owner_email,
            workspace_name="KnowFlow",
            provider="Groq",
            top_k=10,
            default_scope="all",
        )

    token = new_session_token()
    expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=settings.auth_session_ttl_seconds
    )
    AuthSessionRepository(db).create(
        user_id=owner.id,
        token_hash=hash_session_token(token),
        expires_at=expires_at,
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.auth_session_ttl_seconds,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
        path="/",
    )
    return AuthenticatedOwner(email=owner_email)


@router.get("/session", response_model=AuthenticatedOwner)
async def current_session(
    user_id: Annotated[UUID, Depends(get_current_user_id)],
    db: Annotated[Session, Depends(get_db_session)],
) -> AuthenticatedOwner:
    owner = db.get(User, user_id)
    if owner is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return AuthenticatedOwner(email=owner.email or "")


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db_session)],
    _user_id: Annotated[UUID, Depends(get_current_user_id)],
    _: Annotated[None, Depends(require_same_origin)],
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE_NAME)] = None,
) -> Response:
    if session_token:
        AuthSessionRepository(db).revoke(
            hash_session_token(session_token),
            datetime.now(timezone.utc),
        )
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
