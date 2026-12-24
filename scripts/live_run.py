"""One approved LIVE run, recorded so every later fix can be tested offline against it.

    uv run python scripts/live_run.py              # shows what it would do; sends nothing
    uv run python scripts/live_run.py --approve    # does it
    uv run python scripts/live_run.py --academic --question "..."   # a literature review

Uses the providers and keys in `.env`. Writes only under `data/live/<time>/`: the database, the
report, a scorecard and the recordings (with the MANIFEST that lets them replay). The canonical
recording in `cache/recorded` is not touched.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import sqlite3
import ssl
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from scorecard import score  # noqa: E402

from backend.controller import academic_settings, run_research  # noqa: E402
from backend.gateway.llm import PROVIDER_BASE_URLS  # noqa: E402
from backend.scholar.export import FILES, build_file  # noqa: E402
from backend.scholar.plan import academic_budget  # noqa: E402
from backend.store import repo  # noqa: E402
from backend.store.db import init_db  # noqa: E402
from contracts.config import Settings  # noqa: E402

QUESTION = "Should a company launch an electric scooter subscription service in Bengaluru in 2027?"


ACADEMIC_QUESTION = "Do later school start times improve sleep and grades in teenagers?"
SCHOLAR_HOSTS = ["api.openalex.org", "api.crossref.org", "www.ebi.ac.uk", "export.arxiv.org",
                 "eutils.ncbi.nlm.nih.gov"]  # fmt: skip


def hosts(settings: Settings, academic: bool = False) -> list[str]:
    base = PROVIDER_BASE_URLS.get(settings.llm_provider, settings.llm_provider)
    out = [urlparse(base).hostname or ""]
    if academic:
        out += SCHOLAR_HOSTS
    elif settings.search_provider == "tavily":
        out.append("api.tavily.com")
    return [h for h in out if h]


def tls_problem(host: str) -> str | None:
    """A handshake only, before any credit is spent: some networks intercept TLS."""
    try:
        context = ssl.create_default_context()
        with socket.create_connection((host, 443), timeout=10) as raw:
            with context.wrap_socket(raw, server_hostname=host):
                return None
    except OSError as exc:
        return f"{type(exc).__name__}: {exc}"


def manifest(settings: Settings, question: str, label: str) -> dict[str, object]:
    t = settings.thresholds
    return {
        "label": label,
        "question": question,
        "scope": {"geography": None, "time_horizon": None, "constraints": None},
        "note": "Recorded by scripts/live_run.py.",
        "knobs": {
            "compact_json": settings.llm_compact_json,
            "passages_per_slot": t.passages_per_slot_source,
            "verifier_batch": settings.verifier_batch_size,
            "extractor_batch": settings.extractor_batch_size,
            "extractor_min_overlap": t.extractor_min_overlap,
            "followup_fetch_reserve": t.followup_fetch_reserve,
            "demote_aggregators": t.demote_aggregators,
            "rank_by_place": t.rank_by_place,
            "focused_queries": t.focused_queries,
            "cross_slot_min_overlap": t.cross_slot_min_overlap,
            "quality_v2": t.quality_v2,
            "trusted_sources": t.trusted_sources,
            "budget": settings.budget.model_dump(),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--approve", action="store_true", help="spend credits and go")
    parser.add_argument("--academic", action="store_true", help="a literature review from papers")
    parser.add_argument("--question")
    args = parser.parse_args()
    args.question = args.question or (ACADEMIC_QUESTION if args.academic else QUESTION)

    settings = Settings.from_env()
    if args.academic:
        settings = settings.model_copy(update={"budget": academic_budget(settings.budget)})
    b = settings.budget
    print(f"question   {args.question}")
    if args.academic:
        print(f"search     OpenAlex, Europe PMC, arXiv: at most {b.max_searches} searches")
        print(f"lookups    Crossref and OpenAlex: at most {settings.thresholds.paper_lookups}")
    else:
        print(f"search     {settings.search_provider}: at most {b.max_searches} searches")
    if settings.search_extra_providers and not args.academic:
        print(f"extra      {', '.join(settings.search_extra_providers)} (same queries)")
    print(f"model      {settings.llm_model_fast} / {settings.llm_model_strong}")
    print(f"           at most {b.max_llm_calls} calls and about ${b.max_cost_usd:.2f}")
    print(f"pages      at most {b.max_fetches} fetched")
    print(f"time       wraps up at {b.max_wall_seconds_soft / 60:.0f} minutes")
    t = settings.thresholds
    print(f"pipeline   quality_v2={t.quality_v2}, trusted_sources={t.trusted_sources}")
    if not args.approve:
        print("\nNothing was sent. Add --approve to run it.")
        return 0

    missing = [
        name
        for name, value in (
            ("SARVAM_SEARCH_API_KEY", settings.search_api_key.get_secret_value()),
            ("SARVAM_LLM_API_KEY", settings.llm_api_key.get_secret_value()),
        )
        if not value and not (args.academic and name == "SARVAM_SEARCH_API_KEY")
    ]
    if missing:
        print(f"\nMissing in .env: {', '.join(missing)}")
        return 1
    for host in hosts(settings, args.academic):
        problem = tls_problem(host)
        if problem:
            print(f"\nCannot reach {host}: {problem}\nSwitch network and run again. Nothing spent.")
            return 1

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    out = Path("data/live") / stamp
    recordings = out / "recorded"
    recordings.mkdir(parents=True)
    settings = settings.model_copy(
        update={
            "db_path": out / "live.db",
            "artifact_dir": out / "artifacts",
            "record_dir": recordings,
        }
    )
    used = academic_settings(settings) if args.academic else settings
    used.record_dir.mkdir(parents=True, exist_ok=True)
    (used.record_dir / "MANIFEST.json").write_text(
        json.dumps(manifest(used, args.question, stamp), indent=1), encoding="utf-8"
    )
    os.environ["SARVAM_RECORD"] = "1"
    conn = init_db(settings.db_path)
    conn.execute(
        "INSERT INTO runs (id, question, scope_json, mode, budget_json, status, started_at,"
        " research_type) VALUES ('R1', ?, '{}', 'LIVE', ?, 'queued', ?, ?)",
        (
            args.question,
            b.model_dump_json(),
            datetime.now(UTC).isoformat(),
            "academic" if args.academic else "market",
        ),
    )
    conn.commit()
    print(f"\nRunning. Output goes to {out.resolve()}")
    asyncio.run(run_research("R1", settings=settings))

    conn.row_factory = sqlite3.Row
    end = conn.execute("SELECT status, stop_state FROM runs WHERE id='R1'").fetchone()
    report = conn.execute("SELECT markdown FROM reports ORDER BY version DESC LIMIT 1").fetchone()
    if report:
        (out / "report.md").write_text(report[0], encoding="utf-8")
        run = repo.get_run(conn, "R1")
        for name in FILES if args.academic and run else ():
            (out / name).write_bytes(build_file(conn, run, name))
    card = "\n".join(f"{k:40} {v}" for k, v in score(conn, "R1").items())
    (out / "scorecard.txt").write_text(card, encoding="utf-8")
    print(f"\nstatus={end['status']} stop_state={end['stop_state']}\n{card}")
    return 0 if end["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
