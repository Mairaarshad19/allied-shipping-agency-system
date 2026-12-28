"""Chat settings, read from the environment at call time (not stored in Settings)."""
import os

DEFAULT_PROVIDER = "fake"
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"


def chat_provider_name() -> str:
    """Prefer CHAT_PROVIDER; LLM_PROVIDER supports the existing deployment config."""
    value = os.getenv("CHAT_PROVIDER", os.getenv("LLM_PROVIDER"))
    if value is None:
        return DEFAULT_PROVIDER
    value = value.strip().lower()
    return "" if value == "none" else value


def gemini_api_key() -> str:
    return os.getenv("LLM_API_KEY", "").strip()


def gemini_model() -> str:
    return os.getenv("LLM_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL


def grok_api_key() -> str:
    return os.getenv("XAI_API_KEY", "").strip()


def grok_model() -> str:
    return os.getenv("XAI_MODEL", "grok-4.7").strip() or "grok-4.7"


def jina_api_key() -> str:
    return os.getenv("JINA_API_KEY", "").strip()


def ollama_base_url() -> str:
    return os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434/v1").strip().rstrip("/")


def ollama_model() -> str:
    return os.getenv("OLLAMA_MODEL", "qwen3:1.7b").strip() or "qwen3:1.7b"
