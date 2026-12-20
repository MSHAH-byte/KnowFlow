import hmac
import re
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import User
from app.auth_security import (
    hash_password,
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


class EmailPasswordPayload(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("A valid email address is required")
        return normalized


class UserRegistration(EmailPasswordPayload):
    password: str = Field(min_length=12, max_length=256)


class AuthenticatedUser(BaseModel):
    email: str


def _initialize_workspace(db: Session, user: User) -> None:
    if WorkspaceSettingsRepository(db).get_by_user_id(user.id) is None:
        display_name = user.display_name or user.email.split("@", 1)[0]
        WorkspaceSettingsRepository(db).upsert(
            user_id=user.id,
            display_name=display_name,
            email=user.email or "",
            workspace_name="KnowFlow",
            provider="Groq",
            top_k=10,
            default_scope="all",
        )


def _create_session(
    db: Session,
    response: Response,
    settings: Settings,
    user_id: UUID,
) -> None:
    token = new_session_token()
    expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=settings.auth_session_ttl_seconds
    )
    AuthSessionRepository(db).create(
        user_id=user_id,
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


@router.post(
    "/register",
    response_model=AuthenticatedUser,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    payload: UserRegistration,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db_session)],
    _: Annotated[None, Depends(require_same_origin)],
) -> AuthenticatedUser:
    user_repo = UserRepository(db)
    if user_repo.get_by_email(payload.email) is not None or (
        settings.owner_email.strip().lower() == payload.email
        and settings.owner_password_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    try:
        user = user_repo.create(
            email=payload.email,
            display_name=payload.email.split("@", 1)[0],
        )
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        ) from exc

    user.password_hash = hash_password(payload.password)
    _initialize_workspace(db, user)
    _create_session(db, response, settings, user.id)
    return AuthenticatedUser(email=payload.email)


@router.post("/login", response_model=AuthenticatedUser)
async def login(
    payload: EmailPasswordPayload,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db_session)],
    _: Annotated[None, Depends(require_same_origin)],
) -> AuthenticatedUser:
    user_repo = UserRepository(db)
    user = user_repo.get_by_email(payload.email)
    legacy_owner_email = settings.owner_email.strip().lower()
    is_legacy_owner = bool(settings.owner_password_hash) and hmac.compare_digest(
        payload.email.encode("utf-8"),
        legacy_owner_email.encode("utf-8"),
    )

    if user is not None and user.password_hash:
        password_matches = verify_password(payload.password, user.password_hash)
    else:
        password_matches = is_legacy_owner and verify_password(
            payload.password,
            settings.owner_password_hash,
        )

    if not password_matches:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if user is None:
        user = user_repo.create(
            email=payload.email,
            display_name=payload.email.split("@", 1)[0],
        )
        user.password_hash = settings.owner_password_hash
    elif not user.password_hash and is_legacy_owner:
        user.password_hash = settings.owner_password_hash

    _initialize_workspace(db, user)
    _create_session(db, response, settings, user.id)
    return AuthenticatedUser(email=user.email or payload.email)


@router.get("/session", response_model=AuthenticatedUser)
async def current_session(
    user_id: Annotated[UUID, Depends(get_current_user_id)],
    db: Annotated[Session, Depends(get_db_session)],
) -> AuthenticatedUser:
    owner = db.get(User, user_id)
    if owner is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return AuthenticatedUser(email=owner.email or "")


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
