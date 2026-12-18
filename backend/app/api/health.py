from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.deps import get_current_user_id_optional
from app.lifespan import get_model_state
from app.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check(
    settings: Settings = Depends(get_settings),
    user_id = Depends(get_current_user_id_optional),
):
    model_state = get_model_state()

    llm_status = {
        "groq": bool(settings.groq_api_key),
        "ollama": settings.is_local and settings.ollama_enabled,
    }

    storage_status = "local" if settings.storage_backend == "local" else "r2"

    return HealthResponse(
        status="ok",
        env=settings.app_env,
        llm=llm_status,
        storage=storage_status,
        chroma="connected" if model_state.loaded else "disconnected",
        models_loaded=model_state.loaded,
    )
