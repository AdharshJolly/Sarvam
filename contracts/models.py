"""Canonical domain models. They define the data model, the stop decision and the typed failures.

The frontend never defines its own copies: TypeScript types are generated from these models
(see contracts/schema_export.py).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_PINNED_URLS = 5  # pages a user can add to a run (CL-20)


class Contract(BaseModel):
    """Base for all contracts: unknown fields are rejected so shapes cannot drift silently."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- enums


class Mode(StrEnum):
    LIVE = "LIVE"
    REPLAY = "REPLAY"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class FailureType(StrEnum):
    """Typed failure states. No silent failures (NFR-04)."""

    RATE_LIMITED = "RATE_LIMITED"
    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
    SOURCE_EMPTY = "SOURCE_EMPTY"
    STEP_FAILED = "STEP_FAILED"
    CLAIM_REJECTED = "CLAIM_REJECTED"
    BLOCKED = "BLOCKED"


class SourceStatus(StrEnum):
    """Source status: found/fetched plus the typed fetch failures."""

    FOUND = "found"
    FETCHED = "fetched"
    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
    SOURCE_EMPTY = "SOURCE_EMPTY"


class SourceType(StrEnum):
    REGULATOR = "regulator"
    SCHOLARLY = "scholarly"
    COMPANY_PRIMARY = "company_primary"
    NEWS = "news"
    BLOG = "blog"
    UNKNOWN = "unknown"


class TaskKind(StrEnum):
    INITIAL = "initial"
    GAP = "gap"
    CHALLENGE = "challenge"


class ClaimStatus(StrEnum):
    PENDING = "pending"
    SUPPORTED = "supported"
    PARTIAL = "partial"
    CONTESTED = "contested"
    REJECTED = "rejected"


class Verdict(StrEnum):
    SUPPORTS = "supports"
    PARTIAL = "partial"
    CONTRADICTS = "contradicts"
    IRRELEVANT = "irrelevant"


class OriginMethod(StrEnum):
    DOMAIN = "domain"
    NEAR_DUPLICATE = "near_duplicate"
    SHARED_NUMBER = "shared_number"
    ATTRIBUTION = "attribution"
    NONE = "none"


class ConflictKind(StrEnum):
    UNIT_ERROR = "unit_error"
    SCOPE_DIFFERENCE = "scope_difference"
    TEMPORAL = "temporal"
    DEFINITION = "definition"
    GENUINE = "genuine"


class ConflictStatus(StrEnum):
    OPEN = "open"
    EXPLAINED = "explained"


class CoverageState(StrEnum):
    RED = "RED"
    AMBER = "AMBER"
    GREEN = "GREEN"


class ChallengeOutcome(StrEnum):
    STRENGTHENED = "strengthened"
    WEAKENED = "weakened"
    UNRESOLVED = "unresolved"


class FinalState(StrEnum):
    SUFFICIENT = "SUFFICIENT"
    SUFFICIENT_WITH_CAVEATS = "SUFFICIENT_WITH_CAVEATS"
    INSUFFICIENT = "INSUFFICIENT"


class TerminationReason(StrEnum):
    CRITERIA_MET = "criteria_met"
    NO_MARGINAL_GAIN = "no_marginal_gain"
    MAX_ROUNDS = "max_rounds"
    BUDGET = "budget"
    TIMEOUT = "timeout"
    USER_STOPPED = "user_stopped"
    BLOCKED = "blocked"


class CertaintyLabel(StrEnum):
    """Per-finding certainty (FR-20)."""

    SUPPORTED = "supported"
    CONTESTED = "contested"
    SINGLE_ORIGIN = "single-origin"
    ASSUMED = "assumed"


# ---------------------------------------------------------------- run inputs


class Scope(Contract):
    """Optional scope for a question (FR-01)."""

    geography: str | None = None
    time_horizon: str | None = None
    constraints: str | None = None


class Budget(Contract):
    """Hard run limits (FR-03). Enforced by the controller / ToolGateway."""

    max_searches: int = 24
    max_fetches: int = 40
    max_llm_calls: int = 250
    max_cost_usd: float = 3.00
    max_wall_seconds_soft: int = 480
    max_wall_seconds_hard: int = 600
    max_followup_rounds: int = 2


# ---------------------------------------------------------------- entities


class Run(Contract):
    id: str
    user_id: str | None = None
    question: str
    scope: Scope = Field(default_factory=Scope)
    mode: Mode
    budget: Budget = Field(default_factory=Budget)
    status: RunStatus = RunStatus.QUEUED
    stop_state: FinalState | None = None
    termination_reason: TerminationReason | None = None
    started_at: datetime
    ended_at: datetime | None = None


class Dimension(Contract):
    id: str
    run_id: str
    name: str
    description: str = ""
    critical: bool = False


class EvidenceSlot(Contract):
    """A named piece of evidence a dimension needs (glossary: Slot)."""

    id: str
    run_id: str
    dimension_id: str
    name: str
    description: str
    critical: bool = False
    attributes: list[str] = Field(default_factory=list)
    min_independent: int = 2
    primary_ok: bool = False


class Task(Contract):
    id: str
    run_id: str
    slot_id: str
    query_text: str
    alt_query: str | None = None  # CL-27: the planner's second, differently aimed search
    kind: TaskKind = TaskKind.INITIAL
    round: int = 0
    status: str = "pending"


class Source(Contract):
    id: str  # S3
    run_id: str
    url: str
    canonical_url: str
    domain: str
    publisher: str | None = None
    source_type: SourceType = SourceType.UNKNOWN
    authority_tier: int = Field(default=3, ge=1, le=3)
    published_at: datetime | None = None
    retrieved_at: datetime | None = None
    content_hash: str | None = None
    status: SourceStatus = SourceStatus.FOUND
    fail_reason: str | None = None
    origin_id: str | None = None
    task_id: str | None = None


class Passage(Contract):
    """Immutable citation target."""

    id: str  # P12
    source_id: str
    idx: int
    text: str
    char_start: int
    char_end: int


class Claim(Contract):
    id: str  # C41
    run_id: str
    slot_id: str
    round: int = 0
    text: str
    entity: str | None = None
    attribute: str | None = None
    value_num: float | None = None
    unit: str | None = None
    period: str | None = None
    quote: str  # verbatim; MUST occur in the cited passage (quote guard, FR-09)
    passage_id: str
    quote_verified: bool = False
    status: ClaimStatus = ClaimStatus.PENDING


class EvidenceLink(Contract):
    id: str
    claim_id: str
    passage_id: str
    verdict: Verdict
    verdict_rationale: str = ""


class Origin(Contract):
    id: str
    run_id: str
    label: str
    method: OriginMethod = OriginMethod.NONE
    member_source_ids: list[str] = Field(default_factory=list)


class Conflict(Contract):
    id: str
    run_id: str
    slot_id: str
    claim_a: str
    claim_b: str
    delta_pct: float
    kind: ConflictKind = ConflictKind.GENUINE
    status: ConflictStatus = ConflictStatus.OPEN
    explanation: str | None = None


class CoverageCell(Contract):
    """One slot in the coverage matrix for one round."""

    id: str
    run_id: str
    round: int
    slot_id: str
    state: CoverageState
    independent_origins: int = 0
    supporting_claims: int = 0
    open_conflicts: int = 0
    reason: str


class Challenge(Contract):
    id: str
    run_id: str
    round: int
    attack: str
    target_slot: str | None = None
    target_claim: str | None = None
    required_evidence: str = ""
    would_change_if: str = ""
    followup_task_ids: list[str] = Field(default_factory=list)
    outcome: ChallengeOutcome | None = None


class Report(Contract):
    id: str
    run_id: str
    version: int
    markdown: str
    certainty_state: FinalState | None = None
    dropped_sentences: list[str] = Field(default_factory=list)


class CriticalSlotCounts(Contract):
    green: int = 0
    amber: int = 0
    red: int = 0


class StopDecision(Contract):
    """Deterministic stop outcome."""

    state: FinalState
    termination_reason: TerminationReason
    critical_slots: CriticalSlotCounts = Field(default_factory=CriticalSlotCounts)
    open_conflicts: int = 0
    challenge_rounds_completed: int = 0
    caveats: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- shared addendum (CL-02, CL-03)


class Phase(StrEnum):
    """Lifecycle phase announced by the phase.entered event (FR-22)."""

    PLAN = "PLAN"
    DISCOVER = "DISCOVER"
    ACQUIRE = "ACQUIRE"
    EXTRACT = "EXTRACT"
    CLAIMS = "CLAIMS"
    VERIFY = "VERIFY"
    ANALYZE = "ANALYZE"
    CHALLENGE = "CHALLENGE"
    STOP_POLICY = "STOP_POLICY"
    SYNTHESIZE = "SYNTHESIZE"


class RunCreate(Contract):
    """POST /api/runs body: question, scope, mode, optional budget overrides."""

    question: str = Field(min_length=1, max_length=2000)
    scope: Scope = Field(default_factory=Scope)
    mode: Mode = Mode.LIVE
    budget: dict[str, int | float] | None = None
    # CL-20: pages the user wants used as evidence. LIVE only; fetched first, never dropped.
    # The count is checked in a validator: a schema maxItems would generate tuple types in TS.
    pinned_urls: list[Annotated[str, Field(min_length=1, max_length=2000)]] = Field(
        default_factory=list
    )

    @field_validator("pinned_urls")
    @classmethod
    def _at_most_max_pinned(cls, urls: list[str]) -> list[str]:
        if len(urls) > MAX_PINNED_URLS:
            raise ValueError(f"at most {MAX_PINNED_URLS} pages can be added to a run")
        return urls


class BudgetUsage(Contract):
    searches: int = 0
    fetches: int = 0
    llm_calls: int = 0
    cost_usd: float = 0.0
    elapsed_seconds: float = 0.0
    tokens: int = 0
    cost_known: bool = False  # False: the provider reported no cost and no price is configured


class PlanTask(Contract):
    id: str
    query: str


class PlanSlot(Contract):
    id: str
    name: str
    description: str
    critical: bool
    attributes: list[str] = Field(default_factory=list)
    min_independent: int = 2
    primary_ok: bool = False
    tasks: list[PlanTask] = Field(default_factory=list)


class PlanDimension(Contract):
    id: str
    name: str
    description: str = ""
    critical: bool
    slots: list[PlanSlot] = Field(default_factory=list)


class Plan(Contract):
    """Planner output; also the plan.created payload."""

    dimensions: list[PlanDimension]
    budget: Budget


class DimensionRollup(Contract):
    dimension_id: str
    state: CoverageState
    reason: str


class RoundRollups(Contract):
    round: int
    rollups: list[DimensionRollup] = Field(default_factory=list)


class RunSummary(Contract):
    """GET /api/runs/{id}"""

    run: Run
    phase: Phase | None = None
    usage: BudgetUsage = Field(default_factory=BudgetUsage)
    stop: StopDecision | None = None


class RunState(Contract):
    """GET /api/runs/{id}/state: snapshot that hydrates the UI. Rejected claims are excluded."""

    run: Run
    phase: Phase | None = None
    plan: Plan | None = None
    tasks: list[Task] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    origins: list[Origin] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    coverage: list[CoverageCell] = Field(default_factory=list)
    rollups: list[RoundRollups] = Field(default_factory=list)
    challenges: list[Challenge] = Field(default_factory=list)
    stop: StopDecision | None = None
    report_version: int | None = None
    last_event_id: int = 0


class ClaimEvidence(Contract):
    """GET /api/runs/{id}/claims/{cid}: the evidence drawer."""

    claim: Claim
    passage: Passage
    quote_start: int | None = None  # offsets of the quote inside passage.text
    quote_end: int | None = None
    source: Source
    origin: Origin | None = None
    verdict: Verdict | None = None
    verdict_rationale: str = ""
    independence: Literal["established", "unestablished"] = "unestablished"


class CitationRef(Contract):
    claim_id: str
    passage_id: str
    source_id: str
    url: str


class ReportView(Contract):
    """GET /api/runs/{id}/report (404 until the first report exists)."""

    run_id: str
    version: int
    markdown: str
    certainty_state: FinalState | None = None
    dropped_sentences: list[str] = Field(default_factory=list)
    citations: list[CitationRef] = Field(default_factory=list)


# ---------------------------------------------------------------- auth contracts


class UserCreate(Contract):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    display_name: str = Field(min_length=1, max_length=100)


class UserLogin(Contract):
    email: str
    password: str


class UserUpdate(Contract):
    display_name: str | None = None
    password: str | None = None


UserRole = Literal["user", "admin"]


class UserPublic(Contract):
    id: str
    email: str
    display_name: str
    created_at: datetime
    last_login_at: datetime | None = None
    role: UserRole = "user"


class AuthResponse(Contract):
    token: str
    user: UserPublic


# ---------------------------------------------------------------- admin portal (B-36, CL-11)


class AdminOverview(Contract):
    users: int
    admins: int
    runs: int
    runs_by_status: dict[str, int]
    runs_by_mode: dict[str, int]
    stop_states: dict[str, int]
    insufficient_runs: int
    total_cost_usd: float
    total_tokens: int


class AdminRunRow(Contract):
    hidden: bool = False
    id: str
    question: str
    mode: Mode
    status: RunStatus
    stop_state: FinalState | None = None
    termination_reason: TerminationReason | None = None
    started_at: datetime
    ended_at: datetime | None = None
    user_id: str | None = None
    user_email: str | None = None
    cost_usd: float
    tokens: int


class AdminRunPage(Contract):
    items: list[AdminRunRow]
    total: int
    limit: int
    offset: int


class AdminRunDetail(Contract):
    run: AdminRunRow
    event_count: int
    cost_usd: float
    tokens: int
    claims_by_status: dict[str, int]
    conflicts_by_status: dict[str, int]
    challenges_by_outcome: dict[str, int]
    coverage_by_state: dict[str, int]  # latest round only


class AdminUserRow(Contract):
    disabled: bool = False
    quota_usd: float | None = None  # None = unlimited
    id: str
    email: str
    display_name: str
    role: UserRole
    created_at: datetime
    last_login_at: datetime | None = None
    run_count: int
    cost_usd: float


class AdminCostDay(Contract):
    date: str  # YYYY-MM-DD (UTC)
    cost_usd: float
    tokens: int


class AdminCostByType(Contract):
    type: str
    cost_usd: float
    tokens: int
    events: int


class AdminCosts(Contract):
    days: int
    total_cost_usd: float
    total_tokens: int
    daily: list[AdminCostDay]
    by_event_type: list[AdminCostByType]


class AdminEvent(Contract):
    id: int
    run_id: str
    ts: datetime
    round: int
    type: str
    cost_usd: float | None = None
    tokens: int | None = None
    summary: str


class AdminActivity(Contract):
    items: list[AdminEvent]


class AdminHealth(Contract):
    status: Literal["healthy", "degraded"]
    db_ok: bool
    db_foreign_keys: bool
    db_journal_mode: str
    schema_version: int
    mode: Literal["live", "replay"] = Field(title="GatewayMode")  # not "Mode": that is the run mode
    budget_defaults: Budget
    running_runs: int
    failures: dict[str, int]


class AdminUserUpdate(Contract):
    """PATCH /admin/users/{id}. Only fields present change; `quota_usd: null` clears the quota."""

    role: UserRole | None = None
    disabled: bool | None = None
    quota_usd: float | None = Field(default=None, ge=0)


class AdminRunUpdate(Contract):
    hidden: bool | None = None


class AdminSettings(Contract):
    default_budget: Budget
    customized: bool = False  # False = environment defaults, True = stored override


class AdminSettingsUpdate(Contract):
    default_budget: Budget


class AdminAction(Contract):
    id: int
    ts: datetime
    actor_id: str
    actor_email: str
    action: str
    target_type: str
    target_id: str
    detail: dict[str, Any] = Field(default_factory=dict)


class AdminAudit(Contract):
    items: list[AdminAction]


class UserUsage(Contract):
    """GET /auth/me/usage: the signed-in user's own runs and metered spend."""

    run_count: int
    cost_usd: float
    quota_usd: float | None = None  # None = unlimited
    remaining_usd: float | None = None  # None = unlimited; never negative
