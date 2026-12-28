"""Public web search for current assistant questions, without shipment context."""
import re
from urllib.parse import quote

import httpx

from .provider import ProviderError

_CURRENT_INFO = re.compile(
    r"\b(latest|current|currently|today|tonight|right now|as of|recent|news|weather|forecast|"
    r"exchange rate|currency rate|market price|port congestion|sailing schedule|vessel schedule|"
    r"search (?:the )?web|look up online)\b",
    re.IGNORECASE,
)
_PRIVATE_REFERENCE = re.compile(
    r"\bASA[-_/][A-Z0-9]+[-_/]\d+\b"
    r"|\b[A-Z]{4}\d{7}\b"
    r"|\b(?:job|shipment|booking|invoice|bill|reference|client)\s*(?:id|no\.?|number|#)\s*[:#-]?\s*[A-Z0-9][A-Z0-9/_-]{2,}\b",
    re.IGNORECASE,
)
_PRIVATE_CONTEXT_TERM = re.compile(
    r"\b(job|shipment|container|client|customer|booking|invoice|bill|supplier|payment|consignment)\b",
    re.IGNORECASE,
)
_MAX_RESULTS = 3
_MAX_RESULT_TEXT = 1400


def current_info_query(message: str, *, has_job_context: bool) -> str | None:
    """Return only a current-information query that is safe to send to public search."""
    query = message.strip()
    if (
        has_job_context
        or not query
        or not _CURRENT_INFO.search(query)
        or _PRIVATE_CONTEXT_TERM.search(query)
        or _PRIVATE_REFERENCE.search(query)
    ):
        return None
    return query[:500]


def search_public_web(query: str, api_key: str) -> list[dict[str, str]]:
    if not api_key:
        raise ProviderError("Jina Search API key is missing", service_name="Jina Search")

    url = f"https://s.jina.ai/{quote(query, safe='')}"
    try:
        response = httpx.get(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
            },
            timeout=httpx.Timeout(20.0, connect=5.0),
        )
        response.raise_for_status()
        data = response.json()["data"]
        if not isinstance(data, list):
            raise ValueError("invalid search response")

        results = []
        for item in data:
            if not isinstance(item, dict):
                continue
            title = item.get("title")
            target_url = item.get("url")
            content = item.get("content") or item.get("description")
            if not isinstance(title, str) or not isinstance(target_url, str) or not isinstance(content, str):
                continue
            if not target_url.startswith(("https://", "http://")):
                continue
            results.append({
                "title": title[:250],
                "url": target_url[:1000],
                "content": content[:_MAX_RESULT_TEXT],
            })
            if len(results) == _MAX_RESULTS:
                break
        return results
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        raise ProviderError(
            f"Jina Search returned HTTP {status}",
            http_status=status,
            transient=status in {408, 429, 500, 502, 503, 504},
            service_name="Jina Search",
        ) from exc
    except httpx.TimeoutException as exc:
        raise ProviderError("Jina Search request timed out", transient=True, service_name="Jina Search") from exc
    except httpx.HTTPError as exc:
        raise ProviderError("Jina Search could not be reached", transient=True, service_name="Jina Search") from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise ProviderError(
            "Jina Search returned an unusable response",
            http_status=502,
            service_name="Jina Search",
        ) from exc
