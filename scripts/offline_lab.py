"""Run the real pipeline against a local model and recorded web pages. Nothing leaves the machine.

    uv run python scripts/offline_lab.py --model sarvam-lab

Search answers come from the pages in `cache/recorded` (ranked against each query), fetches come
from the recorded responses, and the LLM is an Ollama model on localhost. It is for testing prompts
and pipeline logic, not for judging research quality: the web is frozen and the model is small.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.controller import RunnerDeps, run_research  # noqa: E402
from backend.gateway import GatewayError  # noqa: E402
from backend.gateway.fetch import FetchResult  # noqa: E402
from backend.gateway.llm import OpenAICompatLLM  # noqa: E402
from backend.gateway.search import SearchHit  # noqa: E402
from backend.pipeline.discover import relevance  # noqa: E402
from backend.store.db import init_db  # noqa: E402
from contracts.config import Settings  # noqa: E402
from contracts.models import Budget, FailureType  # noqa: E402

QUESTION = "Should a company launch an electric scooter subscription service in Bengaluru in 2027?"


class SchemaClient(httpx.AsyncClient):
    """Constrain the local model to the call's JSON schema; small models drift without it."""

    async def post(self, url, **kwargs):  # type: ignore[no-untyped-def]
        body = kwargs["json"]
        line = body["messages"][0]["content"].split("JSON Schema: ", 1)[1]
        schema, _ = json.JSONDecoder().raw_decode(line)
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "out", "schema": schema},
        }
        return await super().post(url, **kwargs)


class RecordedSearch:
    name = "recorded"

    def __init__(self, folder: Path) -> None:
        self.hits: dict[str, SearchHit] = {}
        for path in sorted(folder.glob("search-*.json")):
            saved = json.loads(path.read_text(encoding="utf-8"))
            for hit in saved.get("response", {}).get("hits", []):
                self.hits.setdefault(hit["url"], SearchHit(**hit))

    async def search(self, query: str, *, max_results: int = 8) -> list[SearchHit]:
        ranked = sorted(self.hits.values(), key=lambda h: (-relevance(h, query), h.url))
        return [h for h in ranked[:max_results] if relevance(h, query) > 0.2]


class RecordedFetcher:
    def __init__(self, folder: Path) -> None:
        self.saved: dict[str, dict] = {}
        for path in sorted(folder.glob("fetch-*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            self.saved[data["key"]["url"]] = data

    async def fetch(self, url: str) -> FetchResult:
        data = self.saved.get(url)
        if data is None:
            raise GatewayError(FailureType.SOURCE_UNAVAILABLE, "not_recorded")
        if "error" in data:
            raise GatewayError(FailureType(data["error"]["failure"]), data["error"]["message"])
        r = data["response"]
        return FetchResult(
            url=r["url"],
            final_url=r["final_url"],
            status_code=r["status_code"],
            content_type=r["content_type"],
            body=base64.b64decode(r["body_b64"]),
            encoding=r["encoding"],
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--question", default=QUESTION)
    parser.add_argument("--out", default="data/lab")
    parser.add_argument("--recordings", default="cache/recorded")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    db = out / "lab.db"
    for stale in out.glob("lab.db*"):
        stale.unlink()
    budget = Budget(
        max_searches=36,
        max_fetches=60,
        max_llm_calls=250,
        max_wall_seconds_soft=14_000,
        max_wall_seconds_hard=14_400,
    )
    # Built from defaults, not from .env: no provider key can reach this process by accident.
    settings = Settings(
        env="development",
        db_path=db,
        artifact_dir=out / "artifacts",
        llm_model_fast=args.model,
        llm_model_strong=args.model,
        search_provider="recorded",
        llm_concurrency=1,
        extractor_batch_size=3,
        budget=budget,
    )
    settings = settings.model_copy(
        update={"thresholds": settings.thresholds.model_copy(update={"extractor_min_overlap": 3})}
    )
    conn = init_db(db)
    conn.execute(
        "INSERT INTO runs (id, question, scope_json, mode, budget_json, status, started_at)"
        " VALUES ('R1', ?, '{}', 'LIVE', ?, 'queued', datetime('now'))",
        (args.question, budget.model_dump_json()),
    )
    conn.commit()
    folder = Path(args.recordings)
    deps = RunnerDeps(
        search=RecordedSearch(folder),
        fetcher=RecordedFetcher(folder),
        llm=OpenAICompatLLM("http://127.0.0.1:11434/v1", "local", client=SchemaClient(timeout=900)),
    )
    asyncio.run(run_research("R1", settings=settings, deps=deps))
    report = conn.execute("SELECT markdown FROM reports ORDER BY version DESC LIMIT 1").fetchone()
    if report:
        (out / "report.md").write_text(report[0], encoding="utf-8")
    end = conn.execute("SELECT status, stop_state FROM runs WHERE id='R1'").fetchone()
    print(f"status={end[0]} stop_state={end[1]} db={db}")
    return 0 if end[0] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
