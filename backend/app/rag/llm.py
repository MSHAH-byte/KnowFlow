import logging
from typing import Any

from app.config import Settings
from app.exceptions import ServiceUnavailableError


logger = logging.getLogger(__name__)


def create_chat_model(provider: str, settings: Settings, timeout: int) -> Any:
    if provider == "groq":
        from langchain_groq import ChatGroq

        return ChatGroq(
            model=settings.groq_model,
            api_key=settings.groq_api_key,
            temperature=0,
            timeout=timeout,
        )
    raise ValueError(f"Unsupported chat provider: {provider}")


def _response_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            item.get("text", "") if isinstance(item, dict) else str(item)
            for item in content
        )
    return str(content)


def generate_with_groq(
    prompt: str,
    settings: Settings,
) -> tuple[str, str, str]:
    if not settings.groq_api_key:
        raise ServiceUnavailableError("All configured chat providers are unavailable")

    try:
        model = create_chat_model(
            "groq",
            settings,
            settings.idempotency_generation_timeout_seconds,
        )
        response = model.invoke(prompt)
        text = _response_text(response.content).strip()
        if not text:
            raise ValueError("Provider returned an empty response")
        return text, "groq", settings.groq_model
    except Exception as exc:
        logger.warning(
            "Chat provider groq failed (%s)",
            type(exc).__name__,
        )
        raise ServiceUnavailableError(
            "All configured chat providers are unavailable"
        ) from exc
