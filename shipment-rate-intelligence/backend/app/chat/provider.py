"""Provider interface for the chatbot. No real AI vendor is wired in yet."""
import json
from dataclasses import dataclass, field
from typing import Any, Protocol

from .settings import chat_provider_name


class ProviderError(Exception):
    """The provider failed or is unavailable."""


@dataclass(frozen=True)
class ProviderMessage:
    role: str  # "system" | "user" | "assistant"
    content: str


@dataclass(frozen=True)
class ProviderResult:
    kind: str  # "proposal" | "question"
    job_query: str | None = None  # job number, booking id, container number or client name
    action_type: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    question: str | None = None


class ChatProvider(Protocol):
    def complete(self, messages: list[ProviderMessage]) -> ProviderResult: ...


class FakeProvider:
    """Deterministic provider for tests and development.

    A user message that contains ``FAKE:<json>`` returns that structured result.
    ``FAKE_ERROR`` raises ProviderError. Anything else asks for details.
    """

    def __init__(self, script: list[ProviderResult] | None = None) -> None:
        self._script = list(script or [])
        self.calls: list[list[ProviderMessage]] = []

    def complete(self, messages: list[ProviderMessage]) -> ProviderResult:
        self.calls.append(messages)
        if self._script:
            return self._script.pop(0)
        text = next((m.content for m in reversed(messages) if m.role == "user"), "")
        if "FAKE_ERROR" in text:
            raise ProviderError("fake provider failure")
        marker = text.find("FAKE:")
        if marker >= 0:
            try:
                data = json.loads(text[marker + 5:])
            except ValueError as exc:
                raise ProviderError("fake provider got bad JSON") from exc
            if not isinstance(data, dict):
                raise ProviderError("fake provider got a non-object")
            payload = data.get("payload")
            return ProviderResult(
                kind=str(data.get("kind", "question")),
                job_query=data.get("job_query"),
                action_type=data.get("action_type"),
                payload=payload if isinstance(payload, dict) else {},
                question=data.get("question"),
            )
        return ProviderResult(kind="question", question="Which job is this about, and what happened?")


def get_provider() -> ChatProvider | None:
    """Return the configured provider, or None when chat is not set up."""
    if chat_provider_name() == "fake":
        return FakeProvider()
    return None
