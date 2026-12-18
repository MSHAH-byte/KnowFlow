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
    if provider == "ollama":
        if settings.is_production or not settings.ollama_enabled:
            raise ValueError("Ollama is only available when enabled in local mode")
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=settings.ollama_model,
            base_url=settings.ollama_base_url,
            temperature=0,
            client_kwargs={"timeout": timeout},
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
    return _generate_with_provider("groq", prompt, settings)


def generate_with_configured_provider(
    prompt: str,
    settings: Settings,
) -> tuple[str, str, str]:
    provider = "ollama" if settings.is_local and settings.ollama_enabled else "groq"
    return _generate_with_provider(provider, prompt, settings)


def _generate_with_provider(
    provider: str,
    prompt: str,
    settings: Settings,
) -> tuple[str, str, str]:
    if provider == "groq" and not settings.groq_api_key:
        raise ServiceUnavailableError("All configured chat providers are unavailable")

    try:
        model = create_chat_model(
            provider,
            settings,
            settings.idempotency_generation_timeout_seconds,
        )
        response = model.invoke(prompt)
        text = _response_text(response.content).strip()
        if not text:
            raise ValueError("Provider returned an empty response")
        model_name = settings.ollama_model if provider == "ollama" else settings.groq_model
        return text, provider, model_name
    except Exception as exc:
        logger.warning(
            "Chat provider %s failed (%s)",
            provider,
            type(exc).__name__,
        )
        raise ServiceUnavailableError(
            f"Configured chat provider {provider} is unavailable"
        ) from exc
