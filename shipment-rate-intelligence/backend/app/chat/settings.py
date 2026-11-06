"""Chat settings, read from the environment at call time (not stored in Settings)."""
import os

DEFAULT_PROVIDER = "fake"


def chat_provider_name() -> str:
    """CHAT_PROVIDER=fake by default. An empty value or 'none' means chat is off."""
    value = os.getenv("CHAT_PROVIDER")
    if value is None:
        return DEFAULT_PROVIDER
    value = value.strip().lower()
    return "" if value == "none" else value
