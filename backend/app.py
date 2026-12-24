"""Sarvam FastAPI application.

Endpoints under /api: health, POST /runs, GET /runs/{id}, GET /runs/{id}/events (SSE),
GET /runs/{id}/state, GET /runs/{id}/claims/{cid}, GET /runs/{id}/report,
GET /runs/{id}/files/{name} (academic runs), GET /runs/{id}/search, GET and POST
/runs/{id}/questions, POST /runs/{id}/papers and /papers/file (academic runs), POST
/runs/{id}/stop.

A run executes as one asyncio task on its own DB connection (decision B-10). In the test env no
work is started unless a runner is injected, so POST /runs stays a pure create (run row + event).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse

from backend import __version__, ask, auth
from backend.admin import actions as admin_actions
from backend.admin.router import build_admin_router
from backend.controller import REPLAY_PROFILE, RunHandle, run_research
from backend.gateway import BudgetExceeded, GatewayError
from backend.limits import Attempts, BodyLimit
from backend.pipeline.claims import locate_quote
from backend.pipeline.discover import classify, pinned_sources
from backend.pipeline.pdftext import UnreadablePdf, clean_pdf_isolated
from backend.scholar import grow
from backend.scholar.export import FILES, build_file
from backend.scholar.plan import academic_budget
from backend.scholar.text import from_plain
from backend.store import repo
from backend.store.db import ThreadLocalConnection, connect, init_db
from backend.store.emit import Emitter
from backend.store.events import append_event, read_events
from contracts.config import Settings
from contracts.events import (
    Event,
    EventType,
    PapersAddedPayload,
    PapersReadPayload,
    RunFailedPayload,
)
from contracts.models import (
    AuthResponse,
    Budget,
    ClaimEvidence,
    FailureType,
    Mode,
    PapersAdd,
    QuestionAsk,
    ReportView,
    ResearchAnswer,
    ResearchType,
    Run,
    RunCreate,
    RunState,
    RunSummary,
    SearchResults,
    SourceType,
    UserCreate,
    UserLogin,
    UserPublic,
    UserUpdate,
    UserUsage,
)

Runner = Callable[[str, Settings, RunHandle], Awaitable[None]]
Grower = Callable[[str, grow.Growth, Settings, RunHandle], Awaitable[None]]

_DEFAULT_FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
MAX_BODY_BYTES = 1024 * 1024
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
HEARTBEAT_SECONDS = 15.0
POLL_SECONDS = 0.25
TERMINAL_EVENTS = {EventType.RUN_COMPLETED, EventType.RUN_FAILED}
TERMINAL_STATUSES = {"completed", "failed"}


async def default_runner(run_id: str, settings: Settings, handle: RunHandle) -> None:
    await run_research(run_id, settings=settings, handle=handle)


async def default_grower(
    run_id: str, growth: grow.Growth, settings: Settings, handle: RunHandle
) -> None:
    await grow.run_growth(run_id, growth, settings=settings, handle=handle)


def _fail_stale_runs(conn: sqlite3.Connection) -> None:
    """A run left `running` by a crash or restart can never finish: mark it failed (typed). A
    finished review that was reading added papers is finished again, with its earlier report."""
    for row in conn.execute("SELECT id FROM runs WHERE status='running'").fetchall():
        if grow.was_finished(conn, row["id"]):
            stopped = PapersReadPayload(failure=FailureType.BLOCKED, message="server restarted")
            grow.close_growth(conn, row["id"], stopped)
            continue
        Emitter(conn, row["id"]).emit(
            EventType.RUN_FAILED,
            RunFailedPayload(failure=FailureType.BLOCKED, message="server restarted"),
        )
        repo.set_run_status(conn, row["id"], "failed", ended=True)


def create_app(
    settings: Settings | None = None,
    *,
    runner: Runner | None = None,
    ask_llm: Any = None,
    grower: Grower | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    if runner is None and settings.env != "test":
        runner = default_runner
    if grower is None and settings.env != "test":
        grower = default_grower

    online = settings.env == "production"

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        init = init_db(settings.db_path)
        _fail_stale_runs(init)
        init.close()
        conn = ThreadLocalConnection(settings.db_path)
        app.state.db = conn
        try:
            yield
        finally:
            tasks = [h.task for h in app.state.runs.values() if h.task and not h.task.done()]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            conn.close()

    app = FastAPI(
        title="Sarvam API",
        description="Sarvam: Evidence-First Autonomous Research Agent",
        version=__version__,
        lifespan=lifespan,
        # The interactive API pages are for development.
        **({"docs_url": None, "redoc_url": None, "openapi_url": None} if online else {}),
    )
    app.state.settings = settings
    app.state.runs = {}  # run id -> RunHandle
    app.state.asking = set()  # run and user ids with a question being answered

    # Per address and account, so that nobody can lock somebody else out; and per address alone.
    guesses = (Attempts(10, 900), Attempts(50, 900))
    sign_ups = Attempts(10, 3600)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if online:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        if request.url.path.startswith(settings.api_prefix):
            response.headers.setdefault("Cache-Control", "no-store")  # a person's own research
        return response

    # The one route that takes more counts its own bytes while it reads them.
    upload_path = re.compile(re.escape(settings.api_prefix) + r"/runs/[^/]+/papers/file")
    app.add_middleware(BodyLimit, most=MAX_BODY_BYTES, except_for=upload_path)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["*"],
    )

    api = APIRouter(prefix=settings.api_prefix)

    def get_auth_token(request: Request) -> str | None:
        header = request.headers.get("Authorization")
        if header and header.startswith("Bearer "):
            return header[7:].strip()
        return None

    def get_current_user(request: Request) -> UserPublic | None:
        token = get_auth_token(request)
        if not token:
            return None
        return auth.get_user_by_token(request.app.state.db, token)

    def require_auth(request: Request) -> UserPublic:
        user = get_current_user(request)
        if not user:
            raise HTTPException(status_code=401, detail="Authentication required")
        return user

    def require_quota(conn: sqlite3.Connection, user_id: str) -> None:
        row = conn.execute("SELECT quota_usd FROM users WHERE id = ?", (user_id,)).fetchone()
        quota = row["quota_usd"] if row else None
        if quota is not None and admin_actions.user_spend(conn, user_id) >= quota:
            raise HTTPException(
                status_code=403,
                detail=f"Cost quota of ${quota:.2f} reached; ask an administrator to raise it",
            )

    def require_free_slot(conn: sqlite3.Connection, user_id: str) -> None:
        """An account with a spending limit does one thing at a time: a limit is checked against
        settled costs, and research started side by side would pass it together."""
        row = conn.execute(
            "SELECT u.quota_usd, (SELECT COUNT(*) FROM runs r WHERE r.user_id = u.id"
            " AND r.status IN ('queued', 'running')) AS busy FROM users u WHERE u.id = ?",
            (user_id,),
        ).fetchone()
        if row and row["quota_usd"] is not None and row["busy"]:
            raise HTTPException(
                status_code=409, detail="Your earlier research is still running; wait or stop it"
            )

    def may_start(request: Request) -> UserPublic | None:
        """The caller, who needs an account when the server asks for one (CL-45)."""
        caller = get_current_user(request)
        if caller is None and settings.require_sign_in:
            raise HTTPException(status_code=401, detail="Sign in to do this")
        return caller

    def require_owner(run: Run, request: Request) -> None:
        """An owned run is its owner's and the admins' only. A run without an owner is open on a
        person's own computer; behind a sign-in, or once hidden, it is for admins only."""
        caller = get_current_user(request)
        if caller is not None and caller.role == "admin":
            return
        if run.user_id is not None:
            allowed = caller is not None and caller.id == run.user_id
        else:
            row = request.app.state.db.execute(
                "SELECT hidden FROM runs WHERE id = ?", (run.id,)
            ).fetchone()
            allowed = not settings.require_sign_in and not row["hidden"]
        if not allowed:
            raise HTTPException(status_code=403, detail="not your run")

    def require_run(conn: sqlite3.Connection, run_id: str) -> Run:
        run = repo.get_run(conn, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"run {run_id} not found")
        return run

    def own_run(request: Request, run_id: str) -> Run:
        """The run, for somebody who may see it. Every route below that names a run starts here."""
        run = require_run(request.app.state.db, run_id)
        require_owner(run, request)
        return run

    def summary(request: Request, run_id: str) -> RunSummary:
        conn = request.app.state.db
        handle = request.app.state.runs.get(run_id)
        usage = handle.usage() if handle else None
        result = repo.build_run_summary(conn, run_id, usage)
        if result is None:
            raise HTTPException(status_code=404, detail=f"run {run_id} not found")
        if handle and handle.gateway:  # read last: a finished run must not show earlier counts
            result = result.model_copy(update={"usage": handle.usage()})
        return result

    @api.get("/health")
    def health(request: Request) -> dict[str, str | bool]:
        journal = request.app.state.db.execute("PRAGMA journal_mode").fetchone()[0]
        # A LIVE run needs an LLM key and a primary search key; without them it fails BLOCKED,
        # so the UI disables LIVE and never starts on it.
        live = bool(
            settings.llm_api_key.get_secret_value() and settings.search_api_key.get_secret_value()
        )
        return {
            "status": "ok",
            "service": "sarvam",
            "version": __version__,
            "env": settings.env,
            "db_journal_mode": journal,
            "live_available": live,
            # Papers are searched in open indexes, so an academic run needs only the model.
            "academic_available": bool(settings.llm_api_key.get_secret_value()),
            "registration_open": settings.registration_open,
            "default_mode": "LIVE" if live and settings.mode == "live" else "REPLAY",
        }

    # ------------------------------------------------------------ auth routes

    @api.post("/auth/register", status_code=201)
    def register(body: UserCreate, request: Request) -> AuthResponse:
        conn = request.app.state.db
        where = request.client.host if request.client else ""
        if not settings.registration_open:
            raise HTTPException(status_code=403, detail="New accounts are closed on this server")
        if online and body.email.strip().lower() in settings.admin_emails:
            # Nobody has proved that the address is theirs: `backend.admin.seed` makes admins.
            raise HTTPException(status_code=403, detail="This account is created on the server")
        if online and sign_ups.blocked(where):
            raise HTTPException(status_code=429, detail="Too many new accounts; try again later")
        sign_ups.add(where)
        try:
            user, token = auth.register_user(
                conn,
                email=body.email,
                password=body.password,
                display_name=body.display_name,
                admin_emails=settings.admin_emails,
                quota_usd=settings.new_user_quota_usd,
            )
            return AuthResponse(token=token, user=user)
        except auth.AuthError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.post("/auth/login")
    def login(body: UserLogin, request: Request) -> AuthResponse:
        conn = request.app.state.db
        where = request.client.host if request.client else ""
        keys = (f"{where} {body.email.strip().lower()[:255]}", where)
        if any(g.blocked(k) for g, k in zip(guesses, keys, strict=True)):
            raise HTTPException(
                status_code=429, detail="Too many failed sign-ins; try again in 15 minutes"
            )
        try:
            user, token = auth.login_user(
                conn,
                email=body.email,
                password=body.password,
                admin_emails=settings.admin_emails,
            )
            guesses[0].clear(keys[0])
            return AuthResponse(token=token, user=user)
        except auth.AuthError as exc:
            for g, k in zip(guesses, keys, strict=True):
                g.add(k)
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    @api.post("/auth/logout")
    def logout(request: Request) -> dict[str, bool]:
        token = get_auth_token(request)
        if token:
            auth.logout_user(request.app.state.db, token)
        return {"ok": True}

    @api.get("/auth/me")
    def me(request: Request) -> UserPublic:
        return require_auth(request)

    @api.get("/auth/me/usage")
    def my_usage(request: Request) -> UserUsage:
        user = require_auth(request)
        conn = request.app.state.db
        quota = conn.execute("SELECT quota_usd FROM users WHERE id = ?", (user.id,)).fetchone()[
            "quota_usd"
        ]
        spent = admin_actions.user_spend(conn, user.id)
        return UserUsage(
            run_count=conn.execute(
                "SELECT COUNT(*) FROM runs WHERE user_id = ?", (user.id,)
            ).fetchone()[0],
            cost_usd=round(spent, 6),
            quota_usd=quota,
            remaining_usd=None if quota is None else max(0.0, round(quota - spent, 6)),
        )

    @api.patch("/auth/me")
    def update_profile(body: UserUpdate, request: Request) -> UserPublic:
        user = require_auth(request)
        try:
            return auth.update_user(
                request.app.state.db,
                user_id=user.id,
                display_name=body.display_name,
                password=body.password,
            )
        except auth.AuthError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.delete("/auth/me")
    def delete_account(request: Request) -> dict[str, bool]:
        user = require_auth(request)
        auth.delete_user_account(request.app.state.db, user.id)
        return {"ok": True}

    # ------------------------------------------------------------ run routes

    @api.get("/runs")
    def list_runs(
        request: Request,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> list[Run]:
        """The caller's runs, newest first, one page at a time."""
        conn = request.app.state.db
        user = get_current_user(request)
        if user:
            rows = conn.execute(
                "SELECT * FROM runs WHERE hidden = 0 AND (user_id = ? OR (user_id IS NULL AND ?))"
                " ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?",
                (user.id, not settings.require_sign_in, limit, offset),
            ).fetchall()
        elif settings.require_sign_in:
            raise HTTPException(status_code=401, detail="Sign in to see your research")
        else:  # anonymous callers only see unowned runs (B-36: no cross-user leak)
            rows = conn.execute(
                "SELECT * FROM runs WHERE hidden = 0 AND user_id IS NULL"
                " ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [repo.row_to_run(r) for r in rows]

    @api.post("/runs", status_code=201)
    async def create_run(body: RunCreate, request: Request) -> Run:
        current_user = may_start(request)
        question = body.question.strip()
        if not question:
            raise HTTPException(status_code=422, detail="question must not be blank")
        if body.pinned_urls and body.mode is Mode.REPLAY:
            raise HTTPException(
                status_code=422,
                detail="Pages can be added to live research only; a recorded demo replays as is",
            )
        academic = body.research_type is ResearchType.ACADEMIC
        if (
            academic
            and body.mode is Mode.REPLAY
            and not (settings.record_dir / "academic" / REPLAY_PROFILE).is_file()
        ):
            raise HTTPException(
                status_code=422,
                detail="There is no recorded academic run to replay yet; choose live research",
            )
        try:
            pinned = pinned_sources(body.pinned_urls)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        conn = request.app.state.db
        base_budget = admin_actions.stored_default_budget(conn) or settings.budget
        try:
            budget = Budget(**{**base_budget.model_dump(), **(body.budget or {})})
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"invalid budget override: {exc}") from exc
        if academic:
            budget = academic_budget(budget)

        if current_user is not None:
            require_quota(conn, current_user.id)
            require_free_slot(conn, current_user.id)
        run = Run(
            id=f"R{secrets.token_hex(4)}",
            user_id=current_user.id if current_user else None,
            question=question,
            research_type=body.research_type,
            scope=body.scope,
            mode=body.mode,
            budget=budget,
            started_at=datetime.now(UTC),
        )
        try:
            conn.execute(
                "INSERT INTO runs (id, user_id, question, scope_json, mode, budget_json, status,"
                " started_at, research_type)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run.id,
                    run.user_id,
                    run.question,
                    run.scope.model_dump_json(),
                    run.mode.value,
                    run.budget.model_dump_json(),
                    run.status.value,
                    run.started_at.isoformat(),
                    run.research_type.value,
                ),
            )
            # append_event commits: the run row and run.started become durable together.
            append_event(
                conn,
                run.id,
                EventType.RUN_STARTED,
                payload={
                    "question": run.question,
                    "mode": run.mode.value,
                    "budget": json.loads(run.budget.model_dump_json()),
                },
            )
            for url, canonical in pinned:  # announced by DISCOVER (CL-20)
                stype, tier, domain = classify(
                    url,
                    run.question if settings.thresholds.trusted_sources else None,
                    trusted=settings.thresholds.trusted_sources,
                )
                if academic:  # the person says it is a paper; its record is looked up in the run
                    stype, tier = SourceType.SCHOLARLY, 2
                repo.insert_source(
                    conn,
                    run.id,
                    url=url,
                    canonical_url=canonical,
                    domain=domain,
                    publisher=domain,
                    source_type=stype.value,
                    authority_tier=tier,
                    task_id=None,
                )
        except sqlite3.Error as exc:
            conn.rollback()
            raise HTTPException(status_code=500, detail="run could not be persisted") from exc
        if runner is not None:
            handle = RunHandle()
            handle.task = asyncio.create_task(runner(run.id, settings, handle))
            request.app.state.runs[run.id] = handle
        return run

    @api.get("/runs/{run_id}")
    def get_run(run_id: str, request: Request) -> RunSummary:
        own_run(request, run_id)
        return summary(request, run_id)

    @api.get("/runs/{run_id}/state")
    def get_state(run_id: str, request: Request) -> RunState:
        own_run(request, run_id)
        state = repo.build_run_state(request.app.state.db, run_id)
        if state is None:
            raise HTTPException(status_code=404, detail=f"run {run_id} not found")
        return state

    @api.get("/runs/{run_id}/claims/{claim_id}")
    def get_claim(run_id: str, claim_id: str, request: Request) -> ClaimEvidence:
        conn = request.app.state.db
        own_run(request, run_id)
        evidence = repo.build_claim_evidence(conn, run_id, claim_id, locate_quote)
        if evidence is None:
            raise HTTPException(status_code=404, detail=f"claim {claim_id} not found")
        return evidence

    @api.get("/runs/{run_id}/report")
    def get_report(run_id: str, request: Request) -> ReportView:
        conn = request.app.state.db
        own_run(request, run_id)
        view = repo.build_report_view(conn, run_id)
        if view is None:
            raise HTTPException(status_code=404, detail="no report yet")
        return view

    @api.get("/runs/{run_id}/files/{name}")
    def get_file(run_id: str, name: str, request: Request) -> Response:
        """A file of a finished literature review: Word, Markdown, CSV, BibTeX, RIS or all."""
        conn = request.app.state.db
        run = own_run(request, run_id)
        if name not in FILES or run.research_type is not ResearchType.ACADEMIC:
            raise HTTPException(status_code=404, detail="no such file for this run")
        try:
            body = build_file(conn, run, name)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail="no report yet") from exc
        return Response(
            body,
            media_type=FILES[name],
            headers={"Content-Disposition": f'attachment; filename="sarvam-{run.id}-{name}"'},
        )

    @api.get("/runs/{run_id}/search")
    def search_run(
        run_id: str,
        request: Request,
        q: str = Query(min_length=2, max_length=300),
        limit: int = Query(default=30, ge=3, le=100),
    ) -> SearchResults:
        """Words in the statements, passages and papers of a run. No model call, no cost."""
        conn = request.app.state.db
        run = own_run(request, run_id)
        return ask.search(conn, run, q, limit)

    @api.get("/runs/{run_id}/questions")
    def list_questions(run_id: str, request: Request) -> list[ResearchAnswer]:
        conn = request.app.state.db
        run = own_run(request, run_id)
        caller = get_current_user(request)
        # The owner of a run, or an admin, reads every question put to it.
        everything = run.user_id is not None or (caller is not None and caller.role == "admin")
        return ask.list_answers(conn, run_id, caller.id if caller else None, everything=everything)

    @api.post("/runs/{run_id}/questions", status_code=201)
    async def ask_question(run_id: str, body: QuestionAsk, request: Request) -> ResearchAnswer:
        """Answer from what this run stored, and nothing else. Two or three model calls."""
        conn = request.app.state.db
        run = own_run(request, run_id)
        question = " ".join(body.question.split())
        if len(question) < 3:
            raise HTTPException(status_code=422, detail="question must not be blank")
        if run.mode is Mode.REPLAY:
            raise HTTPException(
                status_code=409,
                detail="This is a recorded demo: its evidence can be searched, but questions need"
                " live research",
            )
        if run.status not in TERMINAL_STATUSES:
            raise HTTPException(status_code=409, detail="Wait until the research has finished")
        caller = get_current_user(request)
        if caller is not None:
            require_quota(conn, caller.id)
        elif ask.anonymous_attempts(conn, run_id) >= ask.ANONYMOUS_QUESTIONS:
            raise HTTPException(status_code=403, detail="Sign in to ask more about this research")
        return await put_question(request, question, run, caller)

    async def put_question(
        request: Request,
        question: str,
        run: Run,
        caller: UserPublic | None,
        across: list[Run] | None = None,
    ) -> ResearchAnswer:
        asking = request.app.state.asking
        # One at a time per run and per person, so that the quota is checked against settled costs.
        busy = ({run.id} if across is None else set()) | ({caller.id} if caller else set())
        if busy & asking:
            raise HTTPException(status_code=409, detail="The previous question is being answered")
        asking.update(busy)
        try:
            return await ask.answer(
                request.app.state.db,
                run,
                question,
                settings,
                llm=ask_llm,
                asked_by=caller.id if caller else None,
                across=across,
            )
        except BudgetExceeded as exc:
            raise HTTPException(
                status_code=503,
                detail="The question was stopped: too slow or too costly",
            ) from exc
        except GatewayError as exc:
            raise HTTPException(
                status_code=503, detail=f"The question could not be answered: {exc.message}"
            ) from exc
        finally:
            asking.difference_update(busy)

    def everything_of(request: Request) -> tuple[UserPublic, list[Run]]:
        user = require_auth(request)
        shared = not settings.require_sign_in
        return user, ask.finished_runs(request.app.state.db, user.id, shared=shared)

    @api.get("/search")
    def search_everything(
        request: Request,
        q: str = Query(min_length=2, max_length=300),
        limit: int = Query(default=30, ge=3, le=100),
    ) -> SearchResults:
        """Word search over all of the caller's finished research (CL-47)."""
        _, runs = everything_of(request)
        return ask.search(request.app.state.db, runs, q, limit)

    @api.get("/questions")
    def list_everything_asked(request: Request) -> list[ResearchAnswer]:
        return ask.list_across(request.app.state.db, require_auth(request).id)

    @api.post("/questions", status_code=201)
    async def ask_everything(body: QuestionAsk, request: Request) -> ResearchAnswer:
        """Answer from all of the caller's finished research, and nothing else (CL-47)."""
        user, runs = everything_of(request)
        question = " ".join(body.question.split())
        if len(question) < 3:
            raise HTTPException(status_code=422, detail="question must not be blank")
        if not runs:
            raise HTTPException(status_code=409, detail="You have no finished research to ask yet")
        require_quota(request.app.state.db, user.id)
        return await put_question(request, question, runs[0], user, runs)

    def growable(run_id: str, request: Request) -> Run:
        """The run, when papers can be added to it now."""
        may_start(request)
        run = own_run(request, run_id)
        conn = request.app.state.db
        if run.research_type is not ResearchType.ACADEMIC:
            raise HTTPException(status_code=409, detail="Papers can be added to a review only")
        if run.mode is Mode.REPLAY:
            raise HTTPException(
                status_code=409, detail="This is a recorded demo; adding papers needs live research"
            )
        if run.status != "completed" or repo.build_report_view(conn, run_id) is None:
            raise HTTPException(status_code=409, detail="Wait until the review has finished")
        if run_id in request.app.state.asking:
            raise HTTPException(
                status_code=409, detail="Wait until the current question or file is done"
            )
        done = conn.execute(
            "SELECT COUNT(*) FROM events WHERE run_id = ? AND type = ?",
            (run_id, EventType.PAPERS_ADDED.value),
        ).fetchone()[0]
        if done >= grow.MAX_GROWTHS:
            raise HTTPException(
                status_code=409, detail="This review has been extended as often as it can be"
            )
        if run.user_id is not None:  # the owner pays, also when an administrator adds the paper
            require_quota(conn, run.user_id)
            require_free_slot(conn, run.user_id)
        if grower is None:
            raise HTTPException(status_code=503, detail="This server cannot read papers")
        return run

    def start_growth(run: Run, growth: grow.Growth, request: Request) -> RunSummary:
        conn = request.app.state.db
        if why := grow.refusal(conn, run, growth):
            raise HTTPException(status_code=422, detail=why)
        handle = RunHandle(before=summary(request, run.id).usage)
        titles = growth.titles(conn, run.id)
        # One statement decides: of two requests at once only one finds the review finished.
        taken = conn.execute(
            "UPDATE runs SET status = 'running' WHERE id = ? AND status = 'completed'", (run.id,)
        ).rowcount
        if not taken:
            conn.rollback()
            raise HTTPException(status_code=409, detail="The review is already being extended")
        append_event(  # commits both
            conn,
            run.id,
            EventType.PAPERS_ADDED,
            payload=PapersAddedPayload(titles=titles).model_dump(mode="json"),
        )
        assert grower is not None
        request.app.state.runs[run.id] = handle
        handle.task = asyncio.create_task(grower(run.id, growth, settings, handle))
        return summary(request, run.id)

    @api.post("/runs/{run_id}/papers", status_code=202)
    async def add_papers(run_id: str, body: PapersAdd, request: Request) -> RunSummary:
        """Read more papers for a finished review, then write it again (CL-46)."""
        run = growable(run_id, request)
        try:
            links = [url for url, _ in pinned_sources(body.links)]
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        ids = list(dict.fromkeys(body.paper_ids))
        return start_growth(run, grow.Growth(paper_ids=ids, links=links), request)

    @api.post("/runs/{run_id}/papers/file", status_code=202)
    async def add_paper_file(
        run_id: str,
        request: Request,
        name: str = Query(default="paper.pdf", max_length=300),
        title: str = Query(default="", max_length=500),
        paper_id: str | None = Query(default=None, max_length=40),
    ) -> RunSummary:
        """The same for a PDF, sent as the request body. Its text is stored, the file is not."""
        run = growable(run_id, request)
        asking = request.app.state.asking
        asking.add(run_id)
        try:
            body = bytearray()
            async for piece in request.stream():
                body += piece
                if len(body) > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="The file is larger than 25 MB")
            if b"%PDF-" not in body[:1024]:
                raise HTTPException(status_code=422, detail="Only PDF files can be read")
            try:
                text, _ = await clean_pdf_isolated(bytes(body), settings.thresholds.paper_char_cap)
            except UnreadablePdf as exc:
                raise HTTPException(
                    status_code=422,
                    detail="This PDF could not be read; it may be damaged or locked",
                ) from exc
            blocks = from_plain(text)
            if sum(len(t.split()) for _, t in blocks) < grow.MIN_UPLOAD_WORDS:
                raise HTTPException(
                    status_code=422,
                    detail="No text was found in this PDF; a scan has to be made searchable first",
                )
            upload = grow.Upload(
                name=name, title=" ".join(title.split()), blocks=blocks, paper_id=paper_id
            )
        finally:
            asking.discard(run_id)
        # An upload can take minutes: owner, quota and free slot are checked again, with no await
        # between this and the start.
        run = growable(run_id, request)
        return start_growth(run, grow.Growth(upload=upload), request)

    @api.post("/runs/{run_id}/stop", status_code=202)
    def stop_run(run_id: str, request: Request) -> RunSummary:
        run = own_run(request, run_id)
        handle = request.app.state.runs.get(run_id)
        live = handle is not None and handle.task is not None and not handle.task.done()
        if not (run.status == "running" or (run.status == "queued" and live)):
            raise HTTPException(status_code=409, detail=f"run is {run.status}, not running")
        handle.stop_event.set()  # type: ignore[union-attr]
        return summary(request, run_id)

    @api.get("/runs/{run_id}/events")
    async def stream_events(
        run_id: str,
        request: Request,
        after: int = Query(default=0, ge=0),
    ) -> StreamingResponse:
        own_run(request, run_id)
        header = request.headers.get("last-event-id", "")
        start = max(after, int(header) if header.isdigit() else 0)
        return StreamingResponse(
            _event_stream(request, settings, run_id, start),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    api.include_router(build_admin_router(get_current_user))
    app.include_router(api)
    _mount_frontend(app, settings.api_prefix)
    return app


def _mount_frontend(app: FastAPI, api_prefix: str) -> None:
    """Serve the built SPA (single-container deploys). No-op when no build exists (dev, tests)."""
    env_dir = os.environ.get("SARVAM_FRONTEND_DIR")
    dist = Path(env_dir) if env_dir else _DEFAULT_FRONTEND_DIST
    index = dist / "index.html"
    if not index.is_file():
        return
    root = dist.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path == api_prefix.strip("/") or path.startswith(api_prefix.strip("/") + "/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (root / path).resolve()
        if path and candidate.is_file() and root in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)


def _went_on(conn: sqlite3.Connection, ended: Event) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM events WHERE run_id = ? AND id > ? AND type = ? LIMIT 1",
            (ended.run_id, ended.id, EventType.PAPERS_ADDED.value),
        ).fetchone()
        is not None
    )


async def _event_stream(
    request: Request, settings: Settings, run_id: str, after: int
) -> AsyncIterator[str]:
    """SSE: `id:` + `data:` frames only (no `event:` field, decision B-11). Own DB connection."""
    conn = connect(settings.db_path)
    last, idle = after, 0.0
    try:
        while True:
            if await request.is_disconnected():
                return
            events = list(read_events(conn, run_id, last))
            if not events:
                row = conn.execute("SELECT status FROM runs WHERE id=?", (run_id,)).fetchone()
                if row and row["status"] in TERMINAL_STATUSES:
                    events = list(read_events(conn, run_id, last))  # final re-read, then close
                    if not events:
                        return
            for ev in events:
                last, idle = ev.id, 0.0
                if ev.type is EventType.QUESTION_ANSWERED:
                    continue  # the owner's own questions; read through /questions (CL-44)
                if ev.type in TERMINAL_EVENTS and _went_on(conn, ev):
                    continue  # it was not the end: papers were added afterwards (CL-46)
                yield f"id: {ev.id}\ndata: {ev.model_dump_json()}\n\n"
                if ev.type in TERMINAL_EVENTS:
                    return
            if not events:
                await asyncio.sleep(POLL_SECONDS)
                idle += POLL_SECONDS
                if idle >= HEARTBEAT_SECONDS:
                    idle = 0.0
                    yield ": keepalive\n\n"
    finally:
        conn.close()


app = create_app()
