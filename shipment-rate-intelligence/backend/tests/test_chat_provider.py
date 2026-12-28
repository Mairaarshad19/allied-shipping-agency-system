import json

import httpx
import pytest

from backend.app.chat.provider import (
    GeminiProvider,
    GrokProvider,
    OllamaProvider,
    ProviderError,
    ProviderMessage,
    ProviderResult,
    get_provider,
)
from backend.app.chat.routes import _provider_failure_reply


def _gemini_response(result: dict[str, object]) -> httpx.Response:
    return httpx.Response(
        200,
        json={"candidates": [{"content": {"parts": [{"text": json.dumps(result)}]}}]},
        request=httpx.Request("POST", "https://generativelanguage.googleapis.com/test"),
    )


def test_gemini_provider_sends_structured_request_and_parses_proposal(monkeypatch) -> None:
    result = {
        "kind": "proposal",
        "job_query": "ASA-IMP-001",
        "action_type": "add_event",
        "payload": {"event_type": "gate_in", "occurred_at": "2026-10-24T14:30"},
        "question": "",
    }
    captured: dict[str, object] = {}

    def fake_post(url, *, headers, json, timeout):
        captured.update(url=url, headers=headers, body=json, timeout=timeout)
        return _gemini_response(result)

    monkeypatch.setattr("backend.app.chat.provider.httpx.post", fake_post)
    provider = GeminiProvider("test-api-key", "gemini-test")
    messages = [
        ProviderMessage("system", '{"job_number":"ASA-IMP-001","allowed_actions":["add_event"]}'),
        ProviderMessage("user", "The container reached port at 2:30pm."),
    ]

    response = provider.complete(messages)

    assert response == ProviderResult(
        kind="proposal",
        job_query="ASA-IMP-001",
        action_type="add_event",
        payload={"event_type": "gate_in", "occurred_at": "2026-10-24T14:30"},
    )
    assert captured["url"].endswith("/models/gemini-test:generateContent")
    assert captured["headers"] == {"x-goog-api-key": "test-api-key"}
    request_body = captured["body"]
    assert request_body["generationConfig"]["responseMimeType"] == "application/json"
    action_type_enum = request_body["generationConfig"]["responseSchema"]["properties"]["action_type"]["enum"]
    assert "none" in action_type_enum
    assert "" not in action_type_enum
    assert request_body["contents"][-1] == {
        "role": "user",
        "parts": [{"text": "The container reached port at 2:30pm."}],
    }
    assert "untrusted data" in request_body["systemInstruction"]["parts"][0]["text"]


def test_gemini_provider_maps_assistant_history_to_model_role(monkeypatch) -> None:
    def fake_post(url, *, headers, json, timeout):
        assert json["contents"] == [
            {"role": "user", "parts": [{"text": "Which job?"}]},
            {"role": "model", "parts": [{"text": "What job number?"}]},
            {"role": "user", "parts": [{"text": "ASA-IMP-001"}]},
        ]
        return _gemini_response({
            "kind": "question",
            "job_query": "",
            "action_type": "",
            "payload": {},
            "question": "What update should I record?",
        })

    monkeypatch.setattr("backend.app.chat.provider.httpx.post", fake_post)
    response = GeminiProvider("test-api-key", "gemini-test").complete([
        ProviderMessage("system", "{}"),
        ProviderMessage("user", "Which job?"),
        ProviderMessage("assistant", "What job number?"),
        ProviderMessage("user", "ASA-IMP-001"),
    ])

    assert response.kind == "question"
    assert response.job_query is None
    assert response.question == "What update should I record?"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(
            429,
            json={"error": {"message": "rate limited"}},
            request=httpx.Request("POST", "https://generativelanguage.googleapis.com/test"),
        ),
        _gemini_response({"kind": "proposal", "payload": []}),
        httpx.Response(
            200,
            json={"candidates": []},
            request=httpx.Request("POST", "https://generativelanguage.googleapis.com/test"),
        ),
    ],
)
def test_gemini_provider_surfaces_provider_failures(response, monkeypatch) -> None:
    monkeypatch.setattr("backend.app.chat.provider.httpx.post", lambda *args, **kwargs: response)

    with pytest.raises(ProviderError):
        GeminiProvider("test-api-key", "gemini-test").complete([ProviderMessage("user", "hello")])


def test_gemini_provider_requires_api_key(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("CHAT_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    assert get_provider() is None

    monkeypatch.setenv("LLM_API_KEY", "configured-test-key")
    assert isinstance(get_provider(), GeminiProvider)


def test_provider_failure_messages_distinguish_temporary_outages_from_credentials() -> None:
    busy = _provider_failure_reply(ProviderError("overloaded", http_status=503, transient=True))
    credentials = _provider_failure_reply(ProviderError("unauthorized", http_status=403))

    assert "temporarily busy" in busy
    assert "API credentials" in credentials


def test_grok_provider_uses_server_key_and_validates_response(monkeypatch):
    result = {"kind": "proposal", "job_query": "551", "action_type": "add_note", "payload": {"notes": "Called client"}, "question": ""}
    def post(url, *, headers, json, timeout):
        assert url == "https://api.x.ai/v1/chat/completions"
        assert headers["Authorization"] == "Bearer test-key"
        assert json["model"] == "test-model"
        return httpx.Response(200, json={"choices": [{"message": {"content": __import__('json').dumps(result)}}]}, request=httpx.Request("POST", url))
    monkeypatch.setattr("backend.app.chat.provider.httpx.post", post)
    monkeypatch.setenv("CHAT_PROVIDER", "grok")
    monkeypatch.setenv("XAI_API_KEY", "test-key")
    monkeypatch.setenv("XAI_MODEL", "test-model")
    provider = get_provider()
    assert isinstance(provider, GrokProvider)
    assert provider.complete([ProviderMessage("user", "Add a note to 551")]).action_type == "add_note"


def test_ollama_provider_uses_openai_compatible_api_without_cloud_key(monkeypatch):
    result = {
        "kind": "proposal",
        "job_query": "ASA-IMP-001",
        "action_type": "add_note",
        "payload": {"notes": "Called client"},
        "question": "",
    }
    captured = {}

    def post(url, *, json, timeout):
        captured.update(url=url, body=json, timeout=timeout)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": __import__("json").dumps(result)}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.delenv("CHAT_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:11434/v1/")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen3-test")
    monkeypatch.setattr("backend.app.chat.provider.httpx.post", post)

    provider = get_provider()

    assert isinstance(provider, OllamaProvider)
    assert provider.complete([ProviderMessage("user", "Add a note to ASA-IMP-001")]) == ProviderResult(
        kind="proposal",
        job_query="ASA-IMP-001",
        action_type="add_note",
        payload={"notes": "Called client"},
    )
    assert captured["url"] == "http://localhost:11434/v1/chat/completions"
    assert captured["body"]["model"] == "qwen3-test"
    schema = captured["body"]["response_format"]["json_schema"]["schema"]
    assert captured["body"]["response_format"]["type"] == "json_schema"
    assert schema["required"] == ["kind", "job_query", "action_type", "payload", "question"]
    assert schema["properties"]["action_type"]["enum"] == [
        "none",
        "add_event",
        "set_eta",
        "add_container",
        "set_container_number",
        "add_reference",
        "add_charge",
        "record_payment",
        "add_note",
    ]
    assert captured["body"]["stream"] is False


def test_ollama_connection_failure_has_actionable_message(monkeypatch):
    def fail_post(*args, **kwargs):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr("backend.app.chat.provider.httpx.post", fail_post)

    with pytest.raises(ProviderError) as error:
        OllamaProvider("http://localhost:11434/v1", "qwen3-test").complete(
            [ProviderMessage("user", "hello")]
        )

    assert error.value.service_name == "Ollama"
    assert "Ollama is not reachable" in _provider_failure_reply(error.value)


def test_ollama_rejects_empty_question_responses(monkeypatch):
    response = httpx.Response(
        200,
        json={
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "kind": "question",
                        "job_query": "",
                        "action_type": "none",
                        "payload": {},
                        "question": "",
                    })
                }
            }]
        },
        request=httpx.Request("POST", "http://localhost:11434/v1/chat/completions"),
    )
    monkeypatch.setattr("backend.app.chat.provider.httpx.post", lambda *args, **kwargs: response)

    with pytest.raises(ProviderError, match="usable response"):
        OllamaProvider("http://localhost:11434/v1", "qwen3-test").complete(
            [ProviderMessage("user", "What is this system used for?")]
        )


def test_ollama_rejects_proposals_without_a_supported_action(monkeypatch):
    response = httpx.Response(
        200,
        json={
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "kind": "proposal",
                        "job_query": None,
                        "action_type": "none",
                        "payload": {"notes": "An answer"},
                        "question": None,
                    })
                }
            }]
        },
        request=httpx.Request("POST", "http://localhost:11434/v1/chat/completions"),
    )
    monkeypatch.setattr("backend.app.chat.provider.httpx.post", lambda *args, **kwargs: response)

    with pytest.raises(ProviderError, match="usable response"):
        OllamaProvider("http://localhost:11434/v1", "qwen3-test").complete(
            [ProviderMessage("user", "What is this system used for?")]
        )
