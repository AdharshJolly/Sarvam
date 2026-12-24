"""Run controller. Plain code, no orchestration framework.

`run_research` drives the ten-state lifecycle: round 0 runs PLAN to ANALYZE, then each
follow-up round runs CHALLENGE and states 2 to 7 on the delta only, until the stop policy
(`intel/stop.py`, a pure function of the stored tables) ends the run; then SYNTHESIZE. The
controller owns budgets, rounds, wrap-up and failure handling; every failure becomes a typed event.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
from dataclasses import dataclass, field
from typing import Any

from backend.gateway import BudgetExceeded, BudgetWarning, GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.fetch import Fetcher, HttpFetcher
from backend.gateway.llm import llm_from_settings
from backend.gateway.record_replay import RecordMode, RecordReplay
from backend.gateway.replay_ids import ReplayIds
from backend.gateway.scholar import ScholarIndex, scholar_from_settings
from backend.gateway.search import (
    SearchProvider,
    search_extras_from_settings,
    search_fallback_from_settings,
    search_from_settings,
)
from backend.gateway.ssrf import DefaultSSRFGuard
from backend.intel.analyze import create_gap_tasks, run_analyze
from backend.intel.challenge import (
    MAX_ATTACKS,
    evidence_wanted,
    resolve_challenges,
    run_challenge,
)
from backend.intel.deadlines import find_disputes, published_dates
from backend.intel.stop import (
    HARD_LIMITS,
    coverage_states,
    final_decision,
    latest_round,
    marginal_gain,
    next_termination,
    open_conflict_count,
    stop_cells,
)
from backend.intel.verify import run_verify
from backend.pipeline.acquire import run_acquire
from backend.pipeline.claims import run_claims
from backend.pipeline.discover import run_discover
from backend.pipeline.extract import run_extract
from backend.pipeline.plan import run_plan
from backend.scholar import find as scholar_find
from backend.scholar import plan as scholar_plan
from backend.scholar import read as scholar_read
from backend.scholar.judge import assess
from backend.scholar.write import synthesize_review
from backend.store import repo
from backend.store.db import connect
from backend.store.emit import Emitter
from backend.synth.check import check_report
from backend.synth.render import render_markdown, verify_citations
from backend.synth.report_verify import allowed_numbers, verify_report
from backend.synth.writer import eligible_claims, weak_claim_ids, write_draft
from contracts.config import Settings
from contracts.events import (
    BudgetWarningPayload,
    EventType,
    PhaseEnteredPayload,
    ReportDraftPayload,
    ReportVerifiedPayload,
    RoundStartedPayload,
    RunCompletedPayload,
    RunFailedPayload,
    StopDecidedPayload,
)
from contracts.models import (
    Budget,
    BudgetUsage,
    Claim,
    FailureType,
    Mode,
    Passage,
    Phase,
    ResearchType,
    Run,
    StopDecision,
    TerminationReason,
)

log = logging.getLogger("sarvam.controller")


@dataclass
class RunHandle:
    """Live handle for a running run: its task, gateway and stop flag (used by POST /stop)."""

    task: asyncio.Task | None = None
    gateway: ToolGateway | None = None
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    before: BudgetUsage | None = None  # what the run had used before papers were added (CL-46)

    def usage(self) -> BudgetUsage | None:
        if self.gateway is None:
            return self.before
        now = self.gateway.usage()
        if (old := self.before) is None:
            return now
        return BudgetUsage(
            searches=old.searches + now.searches,
            fetches=old.fetches + now.fetches,
            llm_calls=old.llm_calls + now.llm_calls,
            cost_usd=old.cost_usd + now.cost_usd,
            elapsed_seconds=old.elapsed_seconds + now.elapsed_seconds,
            tokens=old.tokens + now.tokens,
            cost_known=old.cost_known and (now.cost_known or now.llm_calls == 0),
        )


@dataclass
class RunnerDeps:
    """Injected providers for tests; anything left None is built from Settings."""

    search: SearchProvider | None = None
    fallback_search: SearchProvider | None = None
    fetcher: Fetcher | None = None
    llm: Any = None
    scholar: ScholarIndex | None = None
    sleep: Any = None


REPLAY_PROFILE = "MANIFEST.json"


def apply_replay_profile(settings: Settings, run: Run) -> tuple[Settings, Run]:
    """Make a REPLAY run use the knobs the recordings were made with.

    Recordings are keyed by request content, so batch sizes, the extractor floor, passages per slot
    and the budget must equal the recording run's, whatever the local .env says. The profile is
    `<record_dir>/MANIFEST.json`; without it the settings are used as given.
    """
    path = settings.record_dir / REPLAY_PROFILE
    if not path.is_file():
        return settings, run
    knobs = json.loads(path.read_text(encoding="utf-8"))["knobs"]
    thresholds = settings.thresholds.model_copy(
        update={
            "passages_per_slot_source": knobs["passages_per_slot"],
            "extractor_min_overlap": knobs["extractor_min_overlap"],
            # Recordings made before CL-19 fetched every source in round 0.
            "followup_fetch_reserve": knobs.get("followup_fetch_reserve", 0.0),
            "demote_aggregators": knobs.get("demote_aggregators", False),
            # Recordings made before CL-23 had none of these.
            "rank_by_place": knobs.get("rank_by_place", False),
            "focused_queries": knobs.get("focused_queries", False),
            "cross_slot_min_overlap": knobs.get("cross_slot_min_overlap", 0),
            "quality_v2": knobs.get("quality_v2", False),
            "trusted_sources": knobs.get("trusted_sources", False),
        }
    )
    settings = settings.model_copy(
        update={
            "extractor_batch_size": knobs["extractor_batch"],
            "verifier_batch_size": knobs["verifier_batch"],
            "llm_compact_json": knobs["compact_json"],
            "thresholds": thresholds,
        }
    )
    return settings, run.model_copy(update={"budget": Budget(**knobs["budget"])})


ACADEMIC_FETCH_SECONDS = 30.0  # papers are larger than web pages, and archives answer slowly


def academic_settings(settings: Settings) -> Settings:
    """A literature review always runs with the quality checks on, may read marked-up articles
    (XML), and keeps its recordings apart from the market ones."""
    ssrf = settings.ssrf.model_copy(
        update={
            "allowed_content_types": (
                *settings.ssrf.allowed_content_types,
                "application/xml",
                "text/xml",
            ),
            "timeout_seconds": max(settings.ssrf.timeout_seconds, ACADEMIC_FETCH_SECONDS),
            "max_response_bytes": max(settings.ssrf.max_response_bytes, 8 * 1024 * 1024),
        }
    )
    thresholds = settings.thresholds.model_copy(
        update={"quality_v2": True, "trusted_sources": True}
    )
    return settings.model_copy(
        update={
            "ssrf": ssrf,
            "thresholds": thresholds,
            "record_dir": settings.record_dir / "academic",
        }
    )


def build_gateway(
    settings: Settings,
    run: Run,
    deps: RunnerDeps | None,
    on_warning,
    replay_ids: ReplayIds | None = None,
) -> ToolGateway:
    """Assemble the gateway for one run. Missing credentials raise a typed BLOCKED error."""
    deps = deps or RunnerDeps()
    kwargs: dict[str, Any] = {}
    if deps.sleep is not None:
        kwargs["sleep"] = deps.sleep
    if run.mode is Mode.REPLAY:
        return ToolGateway(
            settings=settings,
            budget=run.budget,
            mode=Mode.REPLAY,
            recorder=RecordReplay(settings.record_dir, RecordMode.REPLAY),
            on_warning=on_warning,
            replay_ids=replay_ids,
            run_id=run.id,
            **kwargs,
        )
    llm = deps.llm or llm_from_settings(settings)
    academic = run.research_type is ResearchType.ACADEMIC
    if academic:  # the scholarly indexes need no web search account
        kwargs["scholar"] = deps.scholar or scholar_from_settings(settings)
        search = fallback = None
    else:
        search = deps.search or search_from_settings(settings)
        fallback = deps.fallback_search or search_fallback_from_settings(settings)
    fetcher = deps.fetcher or HttpFetcher(settings.ssrf, DefaultSSRFGuard(settings.ssrf))
    return ToolGateway(
        settings=settings,
        budget=run.budget,
        mode=Mode.LIVE,
        search=search,
        fallback_search=fallback,
        extra_search=[] if academic else search_extras_from_settings(settings),
        fetcher=fetcher,
        llm=llm,
        recorder=(
            RecordReplay(settings.record_dir, RecordMode.RECORD)
            if os.environ.get("SARVAM_RECORD") == "1"
            else None
        ),
        on_warning=on_warning,
        run_id=run.id,
        **kwargs,
    )


def _fail(conn, em: Emitter, run_id: str, failure: FailureType, message: str) -> None:
    em.emit(EventType.RUN_FAILED, RunFailedPayload(failure=failure, message=message))
    repo.set_run_status(conn, run_id, "failed", ended=True)


def _wrapup_reason(gateway: ToolGateway) -> TerminationReason | None:
    """Checked between stages: a stop request or the soft time limit triggers wrap-up."""
    if gateway.stop_requested.is_set():
        return TerminationReason.USER_STOPPED
    if gateway.soft_time_exceeded():
        return TerminationReason.TIMEOUT
    return None


def _budget_reason(exc: BudgetExceeded) -> TerminationReason:
    return TerminationReason.TIMEOUT if exc.limit.startswith("wall") else TerminationReason.BUDGET


def _report_context(
    conn: sqlite3.Connection, claims: list[Claim], settings: Settings
) -> dict[str, Any]:
    """What the report verifier knows about the claims beyond their text (trusted_sources only)."""
    if not settings.thresholds.trusted_sources:
        return {}
    published = published_dates(conn, claims)
    return {
        "weak_claims": weak_claim_ids(conn, claims),
        "source_years": {cid: when.year for cid, when in published.items()},
        "disputed": {i for d in find_disputes(claims, published) for i in d.claim_ids},
    }


async def synthesize(
    gateway: ToolGateway,
    conn,
    em: Emitter,
    settings: Settings,
    run: Run,
    decision: StopDecision,
    round: int = 0,
) -> None:
    """SYNTHESIZE: write, clean, render deterministically, prove every citation, store, emit."""
    reason_code = decision.termination_reason
    termination = reason_code if reason_code in HARD_LIMITS else None
    note = f"Wrap-up ({termination.value})." if termination else None
    reason = (
        f"Wrap-up ({termination.value}): writing the report from the evidence already stored."
        if termination
        else "Writing the report from the quote-verified claims."
    )
    em.emit(
        EventType.PHASE_ENTERED,
        PhaseEnteredPayload(phase=Phase.SYNTHESIZE, reason=reason),
        round=round,
    )
    claims = eligible_claims(conn, run.id)
    result = await write_draft(
        gateway,
        conn,
        run,
        claims,
        wrap_up_note=note,
        v2=settings.thresholds.quality_v2,
        trusted=settings.thresholds.trusted_sources,
    )
    verified = verify_report(
        result.draft,
        claims,
        repo.list_dimensions(conn, run.id),
        coverage_states(conn, run.id, latest_round(conn, run.id)),
        allowed_numbers(run),
        **_report_context(conn, claims, settings),
    )
    if settings.thresholds.trusted_sources and result.degraded_reason is None:
        verified, unjudged = await check_report(gateway, conn, verified, claims)
        if unjudged:  # said openly: these statements passed only the citation and number checks
            em.emit(
                EventType.BUDGET_WARNING,
                BudgetWarningPayload(limit="report_check_incomplete", used=unjudged, max=unjudged),
                round=round,
            )
    dropped = [*result.dropped, *verified.dropped]
    markdown = render_markdown(
        conn,
        run,
        verified,
        gateway.usage(),
        settings,
        claims,
        decision=decision,
        degraded_reason=result.degraded_reason,
    )
    verify_citations(conn, run.id, markdown)  # raises CitationError rather than ship a bad cite
    report = repo.insert_report(
        conn,
        run.id,
        markdown=markdown,
        dropped_sentences=dropped,
        certainty_state=decision.state.value,
    )
    em.emit(
        EventType.REPORT_DRAFT,
        ReportDraftPayload(version=report.version),
        round=round,
        metrics=result.metrics,
    )
    em.emit(
        EventType.REPORT_VERIFIED,
        ReportVerifiedPayload(
            version=report.version, dropped_count=len(dropped), certainty_state=decision.state
        ),
        round=round,
    )


async def run_research(
    run_id: str,
    *,
    settings: Settings,
    handle: RunHandle | None = None,
    deps: RunnerDeps | None = None,
) -> None:
    """Drive one run to a terminal event. Uses its own DB connection (decision B-10).

    Round 0 is PLAN to ANALYZE. While the stop policy says "continue", a follow-up round creates gap
    and challenge tasks (CHALLENGE) and runs DISCOVER to ANALYZE on the delta only. A stop request,
    the soft time limit, a budget limit or a provider outage takes the wrap-up path from any point:
    coverage is scored from the evidence already stored (code only, no LLM) and the run goes to
    STOP POLICY and SYNTHESIZE.
    """
    conn = connect(settings.db_path)
    em = Emitter(conn, run_id)
    try:
        run = repo.get_run(conn, run_id)
        if run is None:
            raise GatewayError(FailureType.BLOCKED, f"run {run_id} does not exist")
        academic = run.research_type is ResearchType.ACADEMIC
        if academic:
            settings = academic_settings(settings)
        if run.mode is Mode.REPLAY:
            settings, run = apply_replay_profile(settings, run)
        repo.set_run_status(conn, run_id, "running")

        def warn(w: BudgetWarning) -> None:
            em.emit(
                EventType.BUDGET_WARNING,
                BudgetWarningPayload(limit=w.limit, used=w.used, max=w.max),
            )

        gateway = build_gateway(settings, run, deps, warn, ReplayIds(conn, run_id))
        if handle is not None:
            gateway.stop_requested = handle.stop_event
            handle.gateway = gateway

        # Without a plan there is nothing to wrap up: a planner failure is an unrecoverable failure.
        if academic:
            await scholar_plan.run_plan(gateway, conn, em, run)
        else:
            await run_plan(gateway, conn, em, run_id, run.question, run.scope, run.budget)

        analyzed: set[int] = set()

        async def run_stages(round: int) -> TerminationReason | None:
            discover, acquire, claims = run_discover, run_acquire, run_claims
            if academic:
                discover, acquire = scholar_find.run_find, scholar_read.run_fetch
                claims = scholar_read.run_read

            async def extract() -> None:
                split = scholar_read.run_split if academic else run_extract
                split(conn, em, settings, run_id, round=round)

            async def resolve() -> None:
                if round == 0:
                    return
                trusted = settings.thresholds.trusted_sources
                decisive: dict[str, list[Passage]] = {}
                done = await resolve_challenges(
                    gateway,
                    conn,
                    em,
                    run_id,
                    round=round,
                    whole_run=trusted,
                    decisive=decisive if trusted else None,
                )
                wanted = evidence_wanted(done, decisive, repo.list_slots(conn, run_id))
                # What settled a challenge must be citable in the report (CL-35).
                why = {} if academic else {
                    "reason": "Recording the facts that settled the challenges."
                }  # fmt: skip
                if wanted and await claims(
                    gateway, conn, em, settings, run_id, round=round, only=wanted, **why
                ):
                    await run_verify(gateway, conn, em, settings, run_id, round=round)

            async def analyze() -> None:
                analyzed.add(round)  # set first: a budget error inside still computed coverage
                await run_analyze(gateway, conn, em, settings, run_id, round=round)

            scope = () if academic else (run.scope,)
            stages = (
                lambda: discover(gateway, conn, em, settings, run_id, *scope, round=round),
                lambda: acquire(gateway, conn, em, settings, run_id, round=round),
                extract,
                lambda: claims(gateway, conn, em, settings, run_id, round=round),
                lambda: run_verify(gateway, conn, em, settings, run_id, round=round),
                resolve,
                analyze,
            )
            for stage in stages:
                if (reason := _wrapup_reason(gateway)) is not None:
                    return reason
                try:
                    await stage()
                except BudgetExceeded as exc:
                    return _budget_reason(exc)
                except GatewayError:  # provider outage (BLOCKED): wrap up with current evidence
                    return TerminationReason.BLOCKED
            return None

        async def followup_round(round: int) -> TerminationReason | None:
            # The search budget pays for whole tasks: what it cannot pay for is not planned, and
            # a round it cannot pay for at all is a budget stop (the challenge is then incomplete).
            v2 = settings.thresholds.quality_v2
            # v2 spends one query per follow-up task, so twice as many gaps get a second look.
            per_task = 1 if v2 else settings.thresholds.queries_per_task
            if academic:
                per_task = 2  # by keyword and by meaning
            capacity = (run.budget.max_searches - gateway.usage().searches) // per_task
            pages_left = run.budget.max_fetches - gateway.usage().fetches
            if capacity < 1 or (settings.thresholds.trusted_sources and pages_left < 1):
                return TerminationReason.BUDGET
            try:
                attacks = await run_challenge(
                    gateway,
                    conn,
                    em,
                    run_id,
                    run.question,
                    run.scope,
                    round=round,
                    max_attacks=min(MAX_ATTACKS, max(1, capacity // 2)),
                    strength=[s.model_dump(mode="json") for s in assess(conn, run_id)]
                    if academic
                    else None,
                )
            except BudgetExceeded as exc:
                return _budget_reason(exc)
            except GatewayError:
                return TerminationReason.BLOCKED
            if academic:
                gaps = scholar_find.create_gap_tasks(
                    conn, run_id, round=round, limit=capacity - len(attacks)
                )
            else:
                gaps = create_gap_tasks(
                    conn,
                    run_id,
                    run.scope,
                    round=round,
                    limit=capacity - len(attacks),
                    focused=settings.thresholds.focused_queries,
                    include_red=v2,
                    trusted=settings.thresholds.trusted_sources,
                    include_thin=settings.thresholds.trusted_sources,
                    question=run.question,
                )
            em.emit(
                EventType.ROUND_STARTED,
                RoundStartedPayload(
                    round=round,
                    reason=(
                        f"Re-searching {len(gaps)} weak critical slot(s) and testing "
                        f"{len(attacks)} attack(s) on the conclusion."
                    ),
                    task_ids=[t.id for t in repo.list_tasks(conn, run_id, round=round)],
                ),
                round=round,
            )
            return await run_stages(round)

        round = 0
        termination = await run_stages(0)
        while termination is None:
            gain = (
                marginal_gain(
                    coverage_states(conn, run_id, round - 1), coverage_states(conn, run_id, round)
                )
                if round > 0
                else None
            )
            termination = next_termination(
                stop_cells(conn, run_id, round),
                open_conflict_count(conn, run_id),
                repo.list_challenges(conn, run_id),
                round=round,
                max_rounds=run.budget.max_followup_rounds,
                gain=gain,
                hard_limit=_wrapup_reason(gateway),
                thorough=settings.thresholds.trusted_sources,
            )
            if termination is not None:
                break
            round += 1
            termination = await followup_round(round)

        if round not in analyzed:
            # Wrap-up: the matrix must still show the gaps. Code only, no LLM calls.
            await run_analyze(
                gateway,
                conn,
                em,
                settings,
                run_id,
                round=round,
                explain=False,
                reason=f"Wrap-up ({termination.value}): scoring coverage from stored evidence.",
            )

        em.emit(
            EventType.PHASE_ENTERED,
            PhaseEnteredPayload(
                phase=Phase.STOP_POLICY, reason="Applying the stop rules to the stored evidence."
            ),
            round=round,
        )
        decision = final_decision(
            stop_cells(conn, run_id, latest_round(conn, run_id)),
            open_conflict_count(conn, run_id),
            repo.list_challenges(conn, run_id),
            termination,
        )
        em.emit(EventType.STOP_DECIDED, StopDecidedPayload(decision=decision), round=round)
        repo.set_run_status(
            conn,
            run_id,
            "running",
            termination_reason=decision.termination_reason.value,
            stop_state=decision.state.value,
        )

        if academic:
            await synthesize_review(gateway, conn, em, run, decision, round)
        else:
            await synthesize(gateway, conn, em, settings, run, decision, round)
        em.emit(
            EventType.RUN_COMPLETED,
            RunCompletedPayload(
                stop_state=decision.state, termination_reason=decision.termination_reason
            ),
            round=round,
        )
        repo.set_run_status(conn, run_id, "completed", ended=True)
    except GatewayError as exc:
        _fail(conn, em, run_id, exc.failure, exc.message or exc.failure.value)
    except asyncio.CancelledError:
        _fail(conn, em, run_id, FailureType.BLOCKED, "run cancelled (server shutting down)")
        raise
    except Exception as exc:  # noqa: BLE001 - recorded as a typed failure and logged, never hidden
        log.exception("run %s crashed", run_id)
        _fail(conn, em, run_id, FailureType.STEP_FAILED, f"unexpected {type(exc).__name__}")
    finally:
        if handle is not None and handle.gateway is not None:
            handle.gateway.finish()
        conn.close()
