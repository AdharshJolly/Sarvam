"""Sarvam FastAPI application.

Endpoints under /api: health, POST /runs, GET /runs/{id}, GET /runs/{id}/events (SSE),
GET /runs/{id}/state, GET /runs/{id}/claims/{cid}, GET /runs/{id}/report,
GET /runs/{id}/files/{name} (academic runs), GET /runs/{id}/search, GET and POST
/runs/{id}/questions, POST /runs/{id}/stop.

A run executes as one asyncio task on its own DB connection (decision B-10). In the test env no
work is started unless a runner is injected, so POST /runs stays a pure create (run row + event).
"""

from __future__ import annotations

import asyncio
import json
import os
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
from backend.pipeline.claims import locate_quote
from backend.pipeline.discover import classify, pinned_sources
from backend.scholar.export import FILES, build_file
from backend.scholar.plan import academic_budget
from backend.store import repo
from backend.store.db import ThreadLocalConnection, connect, init_db
from backend.store.emit import Emitter
from backend.store.events import append_event, read_events
from contracts.config import Settings
from contracts.events import EventType, RunFailedPayload
from contracts.models import (
    AuthResponse,
    Budget,
    ClaimEvidence,
    FailureType,
    Mode,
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

_DEFAULT_FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
HEARTBEAT_SECONDS = 15.0
POLL_SECONDS = 0.25
TERMINAL_EVENTS = {EventType.RUN_COMPLETED, EventType.RUN_FAILED}
TERMINAL_STATUSES = {"completed", "failed"}


async def default_runner(run_id: str, settings: Settings, handle: RunHandle) -> None:
    await run_research(run_id, settings=settings, handle=handle)


def _fail_stale_runs(conn: sqlite3.Connection) -> None:
    """A run left `running` by a crash or restart can never finish: mark it failed (typed)."""
    for row in conn.execute("SELECT id FROM runs WHERE status='running'").fetchall():
        Emitter(conn, row["id"]).emit(
            EventType.RUN_FAILED,
            RunFailedPayload(failure=FailureType.BLOCKED, message="server restarted"),
        )
        repo.set_run_status(conn, row["id"], "failed", ended=True)


def create_app(
    settings: Settings | None = None, *, runner: Runner | None = None, ask_llm: Any = None
) -> FastAPI:
    settings = settings or Settings.from_env()
    if runner is None and settings.env != "test":
        runner = default_runner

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
    )
    app.state.settings = settings
    app.state.runs = {}  # run id -> RunHandle
    app.state.asking = set()  # run and user ids with a question being answered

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

    def require_owner(run: Run, request: Request) -> None:
        """Owned runs: owner or admin only (B-36)."""
        if run.user_id is not None:
            caller = get_current_user(request)
            if caller is None or (caller.id != run.user_id and caller.role != "admin"):
                raise HTTPException(status_code=403, detail="not your run")

    def require_run(conn: sqlite3.Connection, run_id: str) -> Run:
        run = repo.get_run(conn, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"run {run_id} not found")
        return run

    def summary(request: Request, run_id: str) -> RunSummary:
        conn = request.app.state.db
        handle = request.app.state.runs.get(run_id)
        usage = handle.gateway.usage() if handle and handle.gateway else None
        result = repo.build_run_summary(conn, run_id, usage)
        if result is None:
            raise HTTPException(status_code=404, detail=f"run {run_id} not found")
        if handle and handle.gateway:  # read last: a finished run must not show earlier counts
            result = result.model_copy(update={"usage": handle.gateway.usage()})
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
            "default_mode": "LIVE" if live and settings.mode == "live" else "REPLAY",
        }

    # ------------------------------------------------------------ auth routes

    @api.post("/auth/register", status_code=201)
    def register(body: UserCreate, request: Request) -> AuthResponse:
        conn = request.app.state.db
        try:
            user, token = auth.register_user(
                conn,
                email=body.email,
                password=body.password,
                display_name=body.display_name,
                admin_emails=settings.admin_emails,
            )
            return AuthResponse(token=token, user=user)
        except auth.AuthError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.post("/auth/login")
    def login(body: UserLogin, request: Request) -> AuthResponse:
        conn = request.app.state.db
        try:
            user, token = auth.login_user(
                conn,
                email=body.email,
                password=body.password,
                admin_emails=settings.admin_emails,
            )
            return AuthResponse(token=token, user=user)
        except auth.AuthError as exc:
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
                "SELECT * FROM runs WHERE hidden = 0 AND (user_id = ? OR user_id IS NULL)"
                " ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?",
                (user.id, limit, offset),
            ).fetchall()
        else:  # anonymous callers only see unowned runs (B-36: no cross-user leak)
            rows = conn.execute(
                "SELECT * FROM runs WHERE hidden = 0 AND user_id IS NULL"
                " ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [repo.row_to_run(r) for r in rows]

    @api.post("/runs", status_code=201)
    async def create_run(body: RunCreate, request: Request) -> Run:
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

        current_user = get_current_user(request)
        if current_user is not None:
            require_quota(conn, current_user.id)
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
        return summary(request, run_id)

    @api.get("/runs/{run_id}/state")
    def get_state(run_id: str, request: Request) -> RunState:
        state = repo.build_run_state(request.app.state.db, run_id)
        if state is None:
            raise HTTPException(status_code=404, detail=f"run {run_id} not found")
        return state

    @api.get("/runs/{run_id}/claims/{claim_id}")
    def get_claim(run_id: str, claim_id: str, request: Request) -> ClaimEvidence:
        conn = request.app.state.db
        require_run(conn, run_id)
        evidence = repo.build_claim_evidence(conn, run_id, claim_id, locate_quote)
        if evidence is None:
            raise HTTPException(status_code=404, detail=f"claim {claim_id} not found")
        return evidence

    @api.get("/runs/{run_id}/report")
    def get_report(run_id: str, request: Request) -> ReportView:
        conn = request.app.state.db
        require_run(conn, run_id)
        view = repo.build_report_view(conn, run_id)
        if view is None:
            raise HTTPException(status_code=404, detail="no report yet")
        return view

    @api.get("/runs/{run_id}/files/{name}")
    def get_file(run_id: str, name: str, request: Request) -> Response:
        """A file of a finished literature review: Word, Markdown, CSV, BibTeX, RIS or all."""
        conn = request.app.state.db
        run = require_run(conn, run_id)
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
        run = require_run(conn, run_id)
        require_owner(run, request)
        return ask.search(conn, run, q, limit)

    @api.get("/runs/{run_id}/questions")
    def list_questions(run_id: str, request: Request) -> list[ResearchAnswer]:
        conn = request.app.state.db
        run = require_run(conn, run_id)
        require_owner(run, request)
        caller = get_current_user(request)
        # The owner of a run, or an admin, reads every question put to it.
        everything = run.user_id is not None or (caller is not None and caller.role == "admin")
        return ask.list_answers(conn, run_id, caller.id if caller else None, everything=everything)

    @api.post("/runs/{run_id}/questions", status_code=201)
    async def ask_question(run_id: str, body: QuestionAsk, request: Request) -> ResearchAnswer:
        """Answer from what this run stored, and nothing else. Two or three model calls."""
        conn = request.app.state.db
        run = require_run(conn, run_id)
        require_owner(run, request)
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
        asking = request.app.state.asking
        # One at a time per run and per person, so that the quota is checked against settled costs.
        busy = {run_id} | ({caller.id} if caller else set())
        if busy & asking:
            raise HTTPException(status_code=409, detail="The previous question is being answered")
        asking.update(busy)
        try:
            return await ask.answer(
                conn, run, question, settings, llm=ask_llm, asked_by=caller.id if caller else None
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

    @api.post("/runs/{run_id}/stop", status_code=202)
    def stop_run(run_id: str, request: Request) -> RunSummary:
        conn = request.app.state.db
        run = require_run(conn, run_id)
        require_owner(run, request)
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
        require_run(request.app.state.db, run_id)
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
