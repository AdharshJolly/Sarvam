"""Offline fakes for the three gateway providers: the whole backend is testable with these."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from backend.gateway import CallMetrics, GatewayError
from backend.gateway.fetch import FetchResult
from backend.gateway.llm import LLMCompletion
from backend.gateway.search import SearchHit


class FakeSearch:
    """Scripted hits per query. A value may be a list of hits or an Exception to raise."""

    def __init__(
        self,
        script: dict[str, list[SearchHit] | Exception] | None = None,
        default: list[SearchHit] | None = None,
        name: str = "fake-search",
    ) -> None:
        self.name = name
        self.script = script or {}
        self.default = default or []
        self.calls: list[str] = []

    async def search(self, query: str, *, max_results: int = 8, **options: Any) -> list[SearchHit]:
        self.calls.append(query)
        out = self.script.get(query, self.default)
        if isinstance(out, Exception):
            raise out
        return list(out)[:max_results]


class FakeFetcher:
    """Scripted FetchResult or GatewayError per URL; unknown URLs are SOURCE_UNAVAILABLE."""

    def __init__(self, script: dict[str, FetchResult | Exception] | None = None) -> None:
        self.script = script or {}
        self.calls: list[str] = []

    async def fetch(self, url: str) -> FetchResult:
        self.calls.append(url)
        out = self.script.get(url)
        if out is None:
            from contracts.models import FailureType

            raise GatewayError(FailureType.SOURCE_UNAVAILABLE, "http_404")
        if isinstance(out, Exception):
            raise out
        return out


def html_result(url: str, html: str, final_url: str | None = None) -> FetchResult:
    return FetchResult(
        url=url,
        final_url=final_url or url,
        status_code=200,
        content_type="text/html",
        body=html.encode("utf-8"),
        encoding="utf-8",
    )


Scripted = str | dict | BaseModel | Exception | Callable[[list[dict[str, str]]], str]


def _plan_as_v2(text: str) -> str:
    """A scripted v1 plan in the v2 shape: each slot's tasks become its queries."""
    try:
        plan = json.loads(text)
        for dim in plan["dimensions"]:
            for slot in dim["slots"]:
                slot["queries"] = [t["query"] for t in slot.pop("tasks")]
        plan.pop("budget", None)
    except (ValueError, KeyError, TypeError):
        return text  # deliberately broken output stays broken
    return json.dumps(plan)


class FakeLLM:
    """Scripted responses per prompt id (parsed from the system message). Each list is consumed in
    order; the last entry repeats. Records every call."""

    def __init__(
        self,
        script: dict[str, list[Scripted] | Scripted],
        *,
        tokens: int | None = 10,
        cost_usd: float | None = None,
        provider: str = "fake-llm",
    ) -> None:
        self.script = {k: v if isinstance(v, list) else [v] for k, v in script.items()}
        self.tokens = tokens
        self.cost_usd = cost_usd
        self.provider = provider
        self.calls: list[dict[str, Any]] = []
        self._index: dict[str, int] = {}

    async def complete(
        self,
        model: str,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> LLMCompletion:
        match = re.search(r"Prompt id: ([\w.\-]+)\.", messages[0]["content"])
        prompt_id = match.group(1) if match else "?"
        self.calls.append(
            {"prompt_id": prompt_id, "model": model, "messages": messages, "temp": temperature}
        )
        key = prompt_id
        if key not in self.script and key.endswith(".v2"):
            key = key[:-1] + "1"  # a v1 script also answers the v2 prompt (CL-27)
        if key == "writer.v5" and key not in self.script:
            key = "writer.v2" if "writer.v2" in self.script else "writer.v1"
        if prompt_id == "report_check.v2" and key not in self.script:
            pairs = json.loads(messages[1]["content"].split("\n\n<source")[0])["pairs"]
            return LLMCompletion(
                json.dumps({"verdicts": [
                    {**{k: p[k] for k in ("claim_id", "passage_id")}, "verdict": "supports"}
                    for p in pairs
                ]}),
                CallMetrics("llm", self.provider, model, 5, tokens=self.tokens),
            )  # fmt: skip
        items = self.script.get(key)
        if not items:
            raise AssertionError(f"FakeLLM has no script for prompt {prompt_id!r}")
        i = self._index.get(key, 0)
        self._index[key] = i + 1
        item = items[min(i, len(items) - 1)]
        if isinstance(item, Exception):
            raise item
        if callable(item):
            text = item(messages)
        elif isinstance(item, BaseModel):
            text = item.model_dump_json()
        elif isinstance(item, dict):
            text = json.dumps(item)
        else:
            text = item
        if prompt_id == "planner.v2" and key == "planner.v1":
            text = _plan_as_v2(text)
        metrics = CallMetrics(
            "llm", self.provider, model, 5, tokens=self.tokens, cost_usd=self.cost_usd
        )
        return LLMCompletion(text, metrics)
