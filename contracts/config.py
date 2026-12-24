"""Typed configuration: one object for all thresholds, limits and paths.

Values come from environment variables (see .env.example); secrets are read here only and must
never be logged, put in prompts or written to events.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from contracts.models import Budget


def read_env_file(path: str | Path = ".env") -> dict[str, str]:
    """Parse a simple KEY=VALUE .env file (stdlib only). A missing file yields no values."""
    file = Path(path)
    if not file.is_file():
        return {}
    values: dict[str, str] = {}
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.split(" #", 1)[0].strip().strip("\"'")
        values[key.strip()] = value
    return values


class Thresholds(BaseModel):
    """Algorithm thresholds. Tuned on the golden questions."""

    model_config = ConfigDict(frozen=True)

    quote_fuzzy_ratio: float = 0.95  # 9.4 quote guard
    near_duplicate_jaccard: float = 0.60  # 9.6 S2
    shingle_words: int = 5  # 9.6 S2
    shared_phrase_words: int = 6  # 9.6 S3
    conflict_tolerance: float = 0.15  # 9.7
    default_min_independent: int = 2  # 9.8
    passage_words_min: int = 120  # FR-07
    passage_words_max: int = 200  # FR-07
    passages_per_slot_source: int = 5  # 5.1; 6 before the LLM optimisation (decision B-32)
    # B-35: an extractor job for a source's OTHER slots needs this many slot words in its best
    # passage (0 = off; the own slot is never gated). Offline: 3 skips ~21% of passages, loses ~4%.
    extractor_min_overlap: int = Field(default=0, ge=0)
    # CL-19: share of max_fetches round 0 leaves for follow-up rounds (0 = fetch everything found).
    followup_fetch_reserve: float = Field(default=0.25, ge=0.0, le=0.9)
    # CL-19: discovery ranks market-research teasers, directories and encyclopedias last in a tier.
    demote_aggregators: bool = True
    # CL-23: discovery ranks hits that mention the question's place (or its region) first.
    rank_by_place: bool = True
    # CL-23: follow-up and second queries start from the slot's own search query plus the place,
    # not the slot title plus raw attribute ids.
    focused_queries: bool = True
    # CL-23: a batched claim may cite another slot's passage from the same batch when the passage
    # shares this many slot words (0 = only the slot's own ranked passages).
    cross_slot_min_overlap: int = Field(default=2, ge=0)
    # CL-27: the quality pipeline: planned query pairs, topic relevance checks, provider text when
    # a fetch fails, relevance-ranked hits and a decision brief. Off replays older runs.
    quality_v2: bool = True
    # CL-32: look for, prefer and require reputable sources (backend/pipeline/trust.py). Off here so
    # that recordings and fixtures keep their behaviour; `Settings.from_env` turns it on.
    trusted_sources: bool = False
    trusted_results_per_query: int = 20  # a search costs one credit however many results it returns
    source_char_cap: int = 60_000  # 5.1
    queries_per_task: int = 2  # FR-04, CL-05
    results_per_query: int = 6  # CL-05
    sources_per_task: int = 4  # CL-05
    # Academic research (CL-41); market runs never read these.
    paper_char_cap: int = 200_000  # a paper's limitations sit at its end
    papers_per_search: int = 25  # records asked of an index per query
    papers_per_task: int = 6  # papers read per search task, within READ_LIMIT and the budget
    paper_routes: int = 4  # addresses tried for one paper's full text
    paper_lookups: int = 160  # record lookups (retraction checks, references) per run
    screen_batch_size: int = 15
    paper_slots: int = 4  # evidence points one paper is read for
    max_initial_tasks: int = 10  # CL-05


class SSRFPolicy(BaseModel):
    """Fetch limits and SSRF guard parameters. Enforced by backend/gateway."""

    model_config = ConfigDict(frozen=True)

    allowed_schemes: tuple[str, ...] = ("http", "https")
    max_redirects: int = 3
    timeout_seconds: float = 12.0
    max_response_bytes: int = 3 * 1024 * 1024
    # Reports and government documents are PDFs and often larger than a web page (CL-18).
    max_pdf_bytes: int = 15 * 1024 * 1024
    allowed_content_types: tuple[str, ...] = (
        "text/html",
        "application/xhtml+xml",
        "application/pdf",
    )
    accept_header: str = "text/html,application/xhtml+xml,application/pdf;q=0.9,*/*;q=0.1"
    block_private_ranges: bool = True  # loopback, private, link-local, metadata endpoints
    user_agent: str = "SarvamResearchBot/0.1 (evidence-first research agent)"


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    env: Literal["development", "test", "production"] = "development"
    mode: Literal["live", "replay"] = "live"

    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_prefix: str = "/api"
    cors_origins: tuple[str, ...] = ("http://localhost:5173",)
    admin_emails: tuple[str, ...] = ()  # B-36: emails promoted to role=admin at register/login
    # CL-45. On by default when SARVAM_ENV=production, off on a person's own computer.
    require_sign_in: bool = False  # nothing can be started or read without an account
    registration_open: bool = True  # anybody may create an account
    new_user_quota_usd: float | None = None  # spending limit an account starts with

    db_path: Path = Path("data/sarvam.db")
    artifact_dir: Path = Path("data/artifacts")
    record_dir: Path = Path("cache/recorded")

    search_provider: str = ""
    search_api_key: SecretStr = SecretStr("")
    search_fallback_provider: str = ""
    search_fallback_api_key: SecretStr = SecretStr("")
    # Extra providers queried alongside the primary, for example "openalex" for scholarly results.
    search_extra_providers: tuple[str, ...] = ()
    # Academic research (CL-41). OpenAlex works without a key on a tenth of the free daily budget.
    openalex_api_key: SecretStr = SecretStr("")

    llm_provider: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_model_fast: str = ""
    llm_model_strong: str = ""

    # USD per 1M tokens (input, output) for local cost estimation when the provider reports no cost.
    # Unset means "no estimate": such calls are labelled unavailable, never guessed.
    llm_price_fast: tuple[float, float] | None = None
    llm_price_strong: tuple[float, float] | None = None
    llm_max_tokens: dict[str, int] = Field(default_factory=dict)  # per-role output ceiling override
    llm_compact_json: bool = True  # compact JSON in LLM payloads (decision B-32)
    verifier_batch_size: int = 5  # claim/passage pairs per verifier call (decision B-25)
    # Slots per extractor call for one source. 1 = the legacy one-call-per-(source, slot) path
    # (default); more = batched extraction (decision B-33, CL-09).
    extractor_batch_size: int = Field(default=1, ge=1)

    fetch_concurrency: int = 8
    llm_concurrency: int = 8

    # CL-27: room for follow-up research. Set here, not on Budget: the planner prompt embeds
    # Budget's schema, so changing its defaults would invalidate every recording.
    budget: Budget = Field(default_factory=lambda: Budget(max_searches=36, max_fetches=80))
    thresholds: Thresholds = Field(default_factory=Thresholds)
    ssrf: SSRFPolicy = Field(default_factory=SSRFPolicy)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Settings:
        # Real environment variables win over .env; an explicit mapping never reads the file.
        e = {**read_env_file(), **os.environ} if environ is None else environ

        def get(name: str, default: str) -> str:
            return e.get(f"SARVAM_{name}", default)

        def pair(name: str) -> tuple[float, float] | None:
            raw = get(name, "")
            if not raw:
                return None
            a, _, c = raw.partition(",")
            return float(a), float(c)

        def kv_ints(name: str) -> dict[str, int]:
            out: dict[str, int] = {}
            for item in get(name, "").split(","):
                if "=" in item:
                    k, _, v = item.partition("=")
                    out[k.strip()] = int(v)
            return out

        d = cls()
        b = d.budget
        online = get("ENV", d.env) == "production"

        def flag(name: str, default: bool) -> bool:
            return get(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "on")

        origins = get("CORS_ORIGINS", ",".join(d.cors_origins))
        return cls(
            env=get("ENV", d.env),  # type: ignore[arg-type]
            mode=get("MODE", d.mode),  # type: ignore[arg-type]
            api_host=get("API_HOST", d.api_host),
            api_port=int(get("API_PORT", str(d.api_port))),
            cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()),
            admin_emails=tuple(
                a.strip().lower() for a in get("ADMIN_EMAILS", "").split(",") if a.strip()
            ),
            require_sign_in=flag("REQUIRE_SIGN_IN", online),
            registration_open=flag("REGISTRATION_OPEN", not online),
            new_user_quota_usd=float(q)
            if (q := get("NEW_USER_QUOTA_USD", "1.00" if online else ""))
            else None,
            db_path=Path(get("DB_PATH", str(d.db_path))),
            artifact_dir=Path(get("ARTIFACT_DIR", str(d.artifact_dir))),
            record_dir=Path(get("RECORD_DIR", str(d.record_dir))),
            search_provider=get("SEARCH_PROVIDER", ""),
            search_api_key=SecretStr(get("SEARCH_API_KEY", "")),
            search_fallback_provider=get("SEARCH_FALLBACK_PROVIDER", ""),
            search_fallback_api_key=SecretStr(get("SEARCH_FALLBACK_API_KEY", "")),
            search_extra_providers=tuple(
                a.strip().lower() for a in get("SEARCH_EXTRA_PROVIDERS", "").split(",") if a.strip()
            ),
            openalex_api_key=SecretStr(get("OPENALEX_API_KEY", "")),
            llm_provider=get("LLM_PROVIDER", ""),
            llm_api_key=SecretStr(get("LLM_API_KEY", "")),
            llm_model_fast=get("LLM_MODEL_FAST", ""),
            llm_model_strong=get("LLM_MODEL_STRONG", ""),
            llm_price_fast=pair("LLM_PRICE_FAST"),
            llm_price_strong=pair("LLM_PRICE_STRONG"),
            llm_max_tokens=kv_ints("LLM_MAX_TOKENS"),
            llm_compact_json=get("LLM_COMPACT_JSON", "1" if d.llm_compact_json else "0")
            in ("1", "true", "True"),
            verifier_batch_size=int(get("VERIFIER_BATCH_SIZE", str(d.verifier_batch_size))),
            # CL-30: one call per (page, topic) spent 122 of 150 calls in a live run, so the
            # quality pipeline batches a page's topics into one call unless told otherwise.
            extractor_batch_size=int(
                get(
                    "EXTRACTOR_BATCH_SIZE",
                    "3" if get("QUALITY_V2", "1") in ("1", "true", "True") else "1",
                )
            ),
            thresholds=Thresholds(
                passages_per_slot_source=int(
                    get("PASSAGES_PER_SLOT", str(d.thresholds.passages_per_slot_source))
                ),
                extractor_min_overlap=int(
                    get("EXTRACTOR_MIN_OVERLAP", str(d.thresholds.extractor_min_overlap))
                ),
                quality_v2=get("QUALITY_V2", "1") in ("1", "true", "True"),
                trusted_sources=get("TRUSTED_SOURCES", get("QUALITY_V2", "1"))
                in ("1", "true", "True"),
                followup_fetch_reserve=float(
                    get("FOLLOWUP_FETCH_RESERVE", str(d.thresholds.followup_fetch_reserve))
                ),
            ),
            fetch_concurrency=int(get("FETCH_CONCURRENCY", str(d.fetch_concurrency))),
            llm_concurrency=int(get("LLM_CONCURRENCY", str(d.llm_concurrency))),
            budget=Budget(
                max_searches=int(get("MAX_SEARCHES", str(b.max_searches))),
                max_fetches=int(get("MAX_FETCHES", str(b.max_fetches))),
                max_llm_calls=int(get("MAX_LLM_CALLS", str(b.max_llm_calls))),
                max_cost_usd=float(get("MAX_COST_USD", str(b.max_cost_usd))),
                max_wall_seconds_soft=int(
                    get("MAX_WALL_SECONDS_SOFT", str(b.max_wall_seconds_soft))
                ),
                max_wall_seconds_hard=int(
                    get("MAX_WALL_SECONDS_HARD", str(b.max_wall_seconds_hard))
                ),
                max_followup_rounds=int(get("MAX_FOLLOWUP_ROUNDS", str(b.max_followup_rounds))),
            ),
        )
