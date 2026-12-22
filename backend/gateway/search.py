"""Search provider interface (one primary provider, one optional fallback). Task T02."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol

import httpx

from backend.gateway import CallMetrics, GatewayError, MetricsSink, http_failure
from contracts.config import Settings
from contracts.models import FailureType


@dataclass(frozen=True)
class SearchHit:
    url: str
    title: str
    snippet: str = ""
    cleaned_text: str | None = (
        None  # provider-supplied text, used as extraction fallback (SOURCE_EMPTY)
    )


class SearchProvider(Protocol):
    name: str

    async def search(self, query: str, *, max_results: int = 8) -> list[SearchHit]:
        """Providers may also take `include_domains` and `country`; the gateway passes them only
        when set."""
        ...


class TavilySearch:
    """Tavily search provider (returns cleaned page text, the extraction fallback)."""

    name = "tavily"
    url = "https://api.tavily.com/search"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient | None = None,
        on_call: MetricsSink | None = None,
        timeout: float = 20.0,
    ) -> None:
        self._api_key = api_key
        self._client = client
        self._on_call = on_call
        self._timeout = timeout

    async def search(
        self,
        query: str,
        *,
        max_results: int = 8,
        include_domains: tuple[str, ...] = (),
        country: str | None = None,
    ) -> list[SearchHit]:
        payload = {"query": query, "max_results": max_results, "include_raw_content": True}
        if include_domains:
            payload["include_domains"] = list(include_domains)
        if country:
            payload["country"] = country
        headers = {"Authorization": f"Bearer {self._api_key}"}
        start = time.perf_counter()
        try:
            client = self._client or httpx.AsyncClient(timeout=self._timeout)
            try:
                resp = await client.post(self.url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            finally:
                if self._client is None:
                    await client.aclose()
            hits = [
                SearchHit(
                    url=r["url"],
                    title=r.get("title", ""),
                    snippet=r.get("content", ""),
                    cleaned_text=r.get("raw_content") or None,
                )
                for r in data["results"]
            ]
        except httpx.HTTPError as exc:
            raise http_failure(self.name, exc) from exc
        except (ValueError, KeyError, TypeError) as exc:
            raise GatewayError(
                FailureType.STEP_FAILED, f"{self.name} returned an unparseable response"
            ) from exc
        if self._on_call:
            latency = int((time.perf_counter() - start) * 1000)
            self._on_call(CallMetrics("search", self.name, None, latency))
        return hits


class ExaSearch:
    """Exa search provider (fallback). Returns full page text with each result."""

    name = "exa"
    url = "https://api.exa.ai/search"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient | None = None,
        on_call: MetricsSink | None = None,
        timeout: float = 20.0,
    ) -> None:
        self._api_key = api_key
        self._client = client
        self._on_call = on_call
        self._timeout = timeout

    async def search(
        self,
        query: str,
        *,
        max_results: int = 8,
        include_domains: tuple[str, ...] = (),
        country: str | None = None,
    ) -> list[SearchHit]:
        payload = {"query": query, "numResults": max_results, "contents": {"text": True}}
        if include_domains:
            payload["includeDomains"] = list(include_domains)
        headers = {"x-api-key": self._api_key}
        start = time.perf_counter()
        try:
            client = self._client or httpx.AsyncClient(timeout=self._timeout)
            try:
                resp = await client.post(self.url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            finally:
                if self._client is None:
                    await client.aclose()
            hits = [
                SearchHit(
                    url=r["url"],
                    title=r.get("title") or "",
                    snippet=(r.get("text") or "")[:300],
                    cleaned_text=r.get("text") or None,
                )
                for r in data["results"]
            ]
        except httpx.HTTPError as exc:
            raise http_failure(self.name, exc) from exc
        except (ValueError, KeyError, TypeError) as exc:
            raise GatewayError(
                FailureType.STEP_FAILED, f"{self.name} returned an unparseable response"
            ) from exc
        if self._on_call:
            latency = int((time.perf_counter() - start) * 1000)
            self._on_call(CallMetrics("search", self.name, None, latency))
        return hits


def _abstract_from_index(index: dict[str, list[int]] | None) -> str:
    """OpenAlex ships abstracts as an inverted index {word: [positions]}; rebuild the text."""
    if not index:
        return ""
    words: dict[int, str] = {}
    for word, positions in index.items():
        for pos in positions:
            words[pos] = word
    return " ".join(words[i] for i in sorted(words))


class OpenAlexSearch:
    """OpenAlex scholarly search. Free; the key is optional (it only raises the rate limit).

    The URL is the open-access PDF when one exists, else the landing page, else the DOI. The
    reconstructed abstract is the extraction fallback (cleaned_text) for paywalled works.
    """

    name = "openalex"
    url = "https://api.openalex.org/works"

    def __init__(
        self,
        api_key: str = "",
        *,
        client: httpx.AsyncClient | None = None,
        on_call: MetricsSink | None = None,
        timeout: float = 20.0,
    ) -> None:
        self._api_key = api_key
        self._client = client
        self._on_call = on_call
        self._timeout = timeout

    async def search(
        self,
        query: str,
        *,
        max_results: int = 8,
        include_domains: tuple[str, ...] = (),
        country: str | None = None,
    ) -> list[SearchHit]:
        params = {"search": query, "per-page": str(max_results)}
        if self._api_key:
            params["api_key"] = self._api_key
        start = time.perf_counter()
        try:
            client = self._client or httpx.AsyncClient(timeout=self._timeout)
            try:
                resp = await client.get(self.url, params=params)
                resp.raise_for_status()
                data = resp.json()
            finally:
                if self._client is None:
                    await client.aclose()
            hits: list[SearchHit] = []
            for r in data["results"]:
                oa = r.get("best_oa_location") or {}
                primary = r.get("primary_location") or {}
                url = (
                    oa.get("pdf_url")
                    or oa.get("landing_page_url")
                    or primary.get("landing_page_url")
                    or r.get("doi")
                )
                if not url:
                    continue
                abstract = _abstract_from_index(r.get("abstract_inverted_index"))
                hits.append(
                    SearchHit(
                        url=url,
                        title=r.get("display_name") or r.get("title") or "",
                        snippet=abstract[:300],
                        cleaned_text=abstract or None,
                    )
                )
        except httpx.HTTPError as exc:
            raise http_failure(self.name, exc) from exc
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise GatewayError(
                FailureType.STEP_FAILED, f"{self.name} returned an unparseable response"
            ) from exc
        if self._on_call:
            latency = int((time.perf_counter() - start) * 1000)
            self._on_call(CallMetrics("search", self.name, None, latency))
        return hits


_PROVIDERS = {"tavily": TavilySearch, "exa": ExaSearch, "openalex": OpenAlexSearch}
_KEYLESS = frozenset({"openalex"})


def _build(provider: str, key: str, label: str, on_call: MetricsSink | None):
    cls = _PROVIDERS.get(provider)
    if cls is None:
        raise GatewayError(FailureType.BLOCKED, f"unsupported or unset {label} {provider!r}")
    return cls(key, on_call=on_call)


def search_from_settings(settings: Settings, *, on_call: MetricsSink | None = None):
    key = settings.search_api_key.get_secret_value()
    provider = settings.search_provider
    if provider in _PROVIDERS and provider not in _KEYLESS and not key:
        raise GatewayError(FailureType.BLOCKED, "SARVAM_SEARCH_API_KEY is not set")
    return _build(provider, key, "SARVAM_SEARCH_PROVIDER", on_call)


def search_fallback_from_settings(settings: Settings, *, on_call: MetricsSink | None = None):
    """The optional fallback provider, or None when SARVAM_SEARCH_FALLBACK_PROVIDER is unset."""
    provider = settings.search_fallback_provider
    if not provider:
        return None
    key = settings.search_fallback_api_key.get_secret_value()
    if not key and provider not in _KEYLESS:
        raise GatewayError(FailureType.BLOCKED, "SARVAM_SEARCH_FALLBACK_API_KEY is not set")
    return _build(provider, key, "SARVAM_SEARCH_FALLBACK_PROVIDER", on_call)


def search_extras_from_settings(
    settings: Settings, *, on_call: MetricsSink | None = None
) -> list[SearchProvider]:
    """Extra providers named in SARVAM_SEARCH_EXTRA_PROVIDERS; they must be keyless (OpenAlex)."""
    out = []
    for name in settings.search_extra_providers:
        if name not in _KEYLESS:
            raise GatewayError(FailureType.BLOCKED, f"unsupported extra search provider {name!r}")
        out.append(_build(name, "", "SARVAM_SEARCH_EXTRA_PROVIDERS", on_call))
    return out
