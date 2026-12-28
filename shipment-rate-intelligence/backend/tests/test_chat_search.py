import httpx
import pytest

from backend.app.chat.provider import ProviderError
from backend.app.chat.routes import _provider_failure_reply
from backend.app.chat.search import current_info_query, search_public_web


def test_current_info_query_only_searches_public_current_questions():
    assert current_info_query("What is the latest shipping news in Pakistan?", has_job_context=False)
    assert current_info_query("What is the latest shipping news?", has_job_context=True) is None
    assert current_info_query("How do I add a shipment event?", has_job_context=False) is None
    assert current_info_query(
        "What is the latest on job ASA-2026-0001?",
        has_job_context=False,
    ) is None
    assert current_info_query(
        "What is today's status for container MSCU1234567?",
        has_job_context=False,
    ) is None
    assert current_info_query(
        "What is the latest information on my shipment?",
        has_job_context=False,
    ) is None


def test_jina_search_sends_only_query_and_limits_public_sources(monkeypatch):
    captured = {}
    content = "x" * 2000
    response_data = {
        "data": [
            {"title": f"Source {index}", "url": f"https://example.com/{index}", "content": content}
            for index in range(4)
        ] + [{"title": "Unsafe URL", "url": "javascript:alert(1)", "content": "ignored"}]
    }

    def fake_get(url, *, headers, timeout):
        captured.update(url=url, headers=headers, timeout=timeout)
        return httpx.Response(200, json=response_data, request=httpx.Request("GET", url))

    monkeypatch.setattr("backend.app.chat.search.httpx.get", fake_get)

    results = search_public_web("current exchange rate USD to PKR", "test-jina-key")

    assert captured["url"] == "https://s.jina.ai/current%20exchange%20rate%20USD%20to%20PKR"
    assert captured["headers"] == {
        "Authorization": "Bearer test-jina-key",
        "Accept": "application/json",
    }
    assert len(results) == 3
    assert len(results[0]["content"]) == 1400
    assert all(result["url"].startswith("https://") for result in results)


def test_jina_search_surfaces_missing_key_and_transient_errors(monkeypatch):
    with pytest.raises(ProviderError) as missing_key:
        search_public_web("current shipping news", "")
    assert missing_key.value.service_name == "Jina Search"

    response = httpx.Response(
        429,
        json={"detail": "rate limited"},
        request=httpx.Request("GET", "https://s.jina.ai/current%20shipping%20news"),
    )
    monkeypatch.setattr("backend.app.chat.search.httpx.get", lambda *args, **kwargs: response)

    with pytest.raises(ProviderError) as rate_limited:
        search_public_web("current shipping news", "test-jina-key")
    assert rate_limited.value.http_status == 429
    assert rate_limited.value.transient


def test_jina_search_provider_errors_are_reported_as_jina(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    error = ProviderError(
        "Jina Search returned HTTP 401",
        http_status=401,
        service_name="Jina Search",
    )

    assert "Jina Search rejected the API credentials" in _provider_failure_reply(error)
