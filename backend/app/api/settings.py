from fastapi import APIRouter, Body, Depends, HTTPException, status
from typing import Annotated
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import Settings, get_settings as get_app_settings
from app.db.repositories import WorkspaceSettingsRepository
from app.deps import get_db_session, get_current_user_id, require_production_auth
from app.schemas import WorkspaceSettings

router = APIRouter(tags=["settings"])


@router.get("/settings", response_model=WorkspaceSettings)
async def read_settings(
    app_settings: Annotated[Settings, Depends(get_app_settings)],
    user_id: Annotated[UUID, Depends(require_production_auth)],
    db: Annotated[Session, Depends(get_db_session)],
):
    repo = WorkspaceSettingsRepository(db)
    settings = repo.get_by_user_id(user_id)
    if settings:
        return WorkspaceSettings(
            display_name=settings.display_name,
            email=settings.email,
            workspace_name=settings.workspace_name,
            provider=settings.provider,
            top_k=settings.top_k,
            default_scope=settings.default_scope,
        )

    if app_settings.is_local:
        # Return defaults for local dev, but don't persist yet
        return WorkspaceSettings(
            display_name="Alex Morgan",
            email="alex@knowflow.ai",
            workspace_name="Northstar Research",
            provider="Gemini Flash",
            top_k=10,
            default_scope="all",
        )

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Settings persistence not implemented in this milestone",
    )


@router.patch("/settings", response_model=WorkspaceSettings)
async def update_settings(
    app_settings: Annotated[Settings, Depends(get_app_settings)],
    user_id: Annotated[UUID, Depends(require_production_auth)],
    db: Annotated[Session, Depends(get_db_session)],
    payload: WorkspaceSettings = Body(...),
):
    repo = WorkspaceSettingsRepository(db)
    settings = repo.upsert(
        user_id=user_id,
        display_name=payload.display_name,
        email=payload.email,
        workspace_name=payload.workspace_name,
        provider=payload.provider,
        top_k=payload.top_k,
        default_scope=payload.default_scope,
    )
    return WorkspaceSettings(
        display_name=settings.display_name,
        email=settings.email,
        workspace_name=settings.workspace_name,
        provider=settings.provider,
        top_k=settings.top_k,
        default_scope=settings.default_scope,
    )
