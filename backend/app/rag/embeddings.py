from app.config import GEMINI_EMBEDDING_MODEL, Settings


def create_embedding_model(settings: Settings):
    if not settings.google_api_key.strip():
        raise RuntimeError("GOOGLE_API_KEY is required for Gemini embeddings")

    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    return GoogleGenerativeAIEmbeddings(
        model=GEMINI_EMBEDDING_MODEL,
        api_key=settings.google_api_key,
    )
