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


class ResearchType(StrEnum):
    """What a run researches (CL-41): a market decision on the web, or the scholarly literature."""

    MARKET = "market"
    ACADEMIC = "academic"


class StudyDesign(StrEnum):
    """How a paper produced its result (CL-41)."""

    SYSTEMATIC_REVIEW = "systematic_review"  # with or without a meta-analysis
    RANDOMISED_TRIAL = "randomised_trial"
    EXPERIMENT = "experiment"  # controlled, not randomised on people: lab, field, quasi
    BENCHMARK = "benchmark"  # computational comparison on shared data
    COHORT = "cohort"
    CASE_CONTROL = "case_control"
    CROSS_SECTIONAL = "cross_sectional"  # includes surveys
    MODELLING = "modelling"  # simulation or projection
    QUALITATIVE = "qualitative"
    CASE_REPORT = "case_report"
    THEORETICAL = "theoretical"
    NARRATIVE_REVIEW = "narrative_review"
    OPINION = "opinion"
    UNKNOWN = "unknown"


class PaperVersion(StrEnum):
    PUBLISHED = "published"
    PREPRINT = "preprint"
    OTHER = "other"  # thesis, report, dataset, book


class Retraction(StrEnum):
    CLEAR = "clear"  # looked up, no notice found
    RETRACTED = "retracted"
    CONCERN = "concern"  # expression of concern
    CORRECTED = "corrected"
    UNCHECKED = "unchecked"  # no identifier to look up, or the lookup failed


class ReadDepth(StrEnum):
    FULL_TEXT = "full_text"
    ABSTRACT_ONLY = "abstract_only"
    NOT_READ = "not_read"


class Screening(StrEnum):
    """Where a paper stands in the selection of studies."""

    FOUND = "found"  # not judged yet
    INCLUDED = "included"
    RELEVANT = "relevant"  # fits, but the reading budget went to better matches
    EXCLUDED = "excluded"


class FoundBy(StrEnum):
    SEARCH = "search"
    REFERENCE = "reference"  # cited by a paper already included
    CITATION = "citation"  # cites a paper already included
    READER = "reader"  # added by the person who asked


class Stance(StrEnum):
    """What a study's own result says about the statement a slot tests."""

    FOR = "for"
    AGAINST = "against"
    NO_EFFECT = "no_effect"
    MIXED = "mixed"


class Strength(StrEnum):
    HIGH = "high"
    MODERATE = "moderate"
    LOW = "low"
    VERY_LOW = "very_low"
    NONE = "none"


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
    research_type: ResearchType = ResearchType.MARKET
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
    section: str | None = None  # papers only (CL-41): the heading the passage sits under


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
    # Papers only (CL-41). A paper repeating another paper's result is not evidence of its own.
    secondhand: bool = False
    stance: Stance | None = None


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


# ---------------------------------------------------------------- academic research (CL-41)


class CardField(Contract):
    """One field of a study card. Every value carries the words of the paper it comes from."""

    value: str
    quote: str
    passage_id: str


class StudyCard(Contract):
    """What a paper reports about its own study. A field that is None was not found in the text."""

    aim: CardField | None = None
    sample: CardField | None = None
    setting: CardField | None = None
    method: CardField | None = None
    comparison: CardField | None = None
    outcome: CardField | None = None
    result: CardField | None = None
    uncertainty: CardField | None = None
    limitations: CardField | None = None
    funding: CardField | None = None
    data_source: CardField | None = None
    sample_size: int | None = None  # read by code from `sample`


class Paper(Contract):
    """A scholarly work the run found, with where it stands. `source_id` is set once chosen."""

    id: str  # W7
    run_id: str
    source_id: str | None = None
    title: str
    authors: list[str] = Field(default_factory=list)  # "Family, Given"
    year: int | None = None
    venue: str | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    pmid: str | None = None
    pmcid: str | None = None
    openalex_id: str | None = None
    url: str
    work_type: str = "article"
    version: PaperVersion = PaperVersion.OTHER
    cited_by: int | None = None
    found_by: FoundBy = FoundBy.SEARCH
    round: int = 0
    slot_ids: list[str] = Field(default_factory=list)
    screening: Screening = Screening.FOUND
    screening_reason: str = ""
    relevance: int | None = None  # 0 to 3, from the screener
    design: StudyDesign = StudyDesign.UNKNOWN
    retraction: Retraction = Retraction.UNCHECKED
    retraction_note: str | None = None
    read_depth: ReadDepth = ReadDepth.NOT_READ
    text_from: str | None = None  # where the text came from, for example "Europe PMC full text"
    card: StudyCard | None = None


class SearchRecord(Contract):
    """One question put to one index, so the search can be repeated by somebody else."""

    id: int
    run_id: str
    round: int
    provider: str
    kind: str  # keyword | meaning | references | citations
    query: str
    ts: datetime
    results: int
    new_papers: int
    failure: str | None = None


class ReviewProtocol(Contract):
    """Decided before the first search: what counts as a relevant study."""

    review_question: str
    include: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)
    fields: list[str] = Field(default_factory=list)
    year_from: int | None = None
    year_to: int | None = None
    propositions: dict[str, str] = Field(default_factory=dict)  # slot id -> testable statement


class EvidenceStrength(Contract):
    """How far the studies behind one slot can be trusted, and why. Worked out by code."""

    slot_id: str
    strength: Strength
    reasons: list[str] = Field(default_factory=list)
    studies: int = 0
    studies_for: int = 0
    studies_against: int = 0
    studies_no_effect: int = 0
    studies_mixed: int = 0


class ReviewCounts(Contract):
    """The flow of papers through the review, in the order of a PRISMA diagram."""

    found: int = 0  # records returned by every search, before merging
    unique: int = 0
    excluded: int = 0
    excluded_reasons: dict[str, int] = Field(default_factory=dict)
    relevant_not_read: int = 0
    not_retrieved: int = 0
    read_full_text: int = 0
    read_abstract: int = 0
    cited: int = 0


class Review(Contract):
    """Everything an academic run knows about its literature."""

    protocol: ReviewProtocol | None = None
    papers: list[Paper] = Field(default_factory=list)
    searches: list[SearchRecord] = Field(default_factory=list)
    strength: list[EvidenceStrength] = Field(default_factory=list)
    counts: ReviewCounts = Field(default_factory=ReviewCounts)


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
    research_type: ResearchType = ResearchType.MARKET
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
    review: Review | None = None  # academic runs only (CL-41)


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
    paper: Paper | None = None  # academic runs only (CL-41)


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


# ---------------------------------------------------------------- questions about finished research


class PapersAdd(Contract):
    """POST /api/runs/{id}/papers (CL-46): papers for a finished review to read as well. With
    neither, the last attempt is finished if it failed half way."""

    paper_ids: list[str] = Field(default_factory=list)  # found by the run, not read
    links: list[str] = Field(default_factory=list)  # DOI, arXiv or web addresses

    @field_validator("paper_ids", "links")
    @classmethod
    def _at_most_max_added(cls, items: list[str]) -> list[str]:
        if len(items) > MAX_PINNED_URLS:
            raise ValueError(f"at most {MAX_PINNED_URLS} papers can be added at a time")
        return items


class AddedPaper(Contract):
    """What came of one paper a person added."""

    paper_id: str | None = None
    title: str
    read_depth: ReadDepth = ReadDepth.NOT_READ
    note: str = ""  # why it was not read, or not used


class QuestionAsk(Contract):
    """POST /api/runs/{id}/questions (CL-44)."""

    question: str = Field(min_length=3, max_length=1000)


class AnswerPoint(Contract):
    """One result in an answer, with the sentence it comes from."""

    text: str
    quote: str
    passage_id: str
    source_id: str
    label: str  # the study ("Smith et al. 2020") or the site
    title: str = ""
    url: str
    section: str | None = None
    secondhand: bool = False  # the paper repeats earlier research here; not its own result
    run_id: str = ""  # the research it was stored by


class UnreadPaper(Contract):
    paper_id: str
    label: str
    title: str
    url: str
    run_id: str = ""


class ResearchAnswer(Contract):
    """An answer drawn only from what one run stored. `no` means its sources do not say."""

    id: str
    run_id: str
    question: str
    asked_at: datetime
    covered: Literal["yes", "partly", "no"]
    short: str = ""
    points: list[AnswerPoint] = Field(default_factory=list)
    missing: str = ""
    removed: int = 0  # points taken out because their passage did not back them
    unread: list[UnreadPaper] = Field(default_factory=list)  # found by the run, never read
    passages_searched: int = 0
    cost_usd: float | None = None
    across: int = 0  # CL-47: how many finished runs it was put to; 0 for a question about one


class SearchHit(Contract):
    kind: Literal["statement", "passage", "paper"]
    text: str
    label: str
    title: str = ""
    url: str = ""
    section: str | None = None
    claim_id: str | None = None
    passage_id: str | None = None
    source_id: str | None = None
    note: str = ""  # a warning or state the reader needs: retracted, not read
    run_id: str = ""


class SearchResults(Contract):
    """GET /api/runs/{id}/search (CL-44): word search over what the run stored; no model call."""

    query: str
    terms: list[str] = Field(default_factory=list)  # word beginnings to mark in the text
    total: int = 0
    runs: dict[str, str] = Field(default_factory=dict)  # CL-47: question of each run searched
    hits: list[SearchHit] = Field(default_factory=list)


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
