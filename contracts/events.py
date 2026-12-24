"""Event envelope and canonical event types (FR-22).

The events table is the audit log AND the SSE source. Backend and frontend share this shape only
through the generated schema; payload shapes per type are added here as they are implemented.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from contracts.models import (
    AddedPaper,
    Budget,
    Challenge,
    ChallengeOutcome,
    Claim,
    Conflict,
    Contract,
    CoverageCell,
    DimensionRollup,
    FailureType,
    FinalState,
    Mode,
    Origin,
    Phase,
    Plan,
    ResearchAnswer,
    Review,
    Source,
    StopDecision,
    TaskKind,
    TerminationReason,
    Verdict,
)


class EventType(StrEnum):
    RUN_STARTED = "run.started"
    PHASE_ENTERED = "phase.entered"  # CL-02: one event per lifecycle transition (FR-22)
    PLAN_CREATED = "plan.created"
    TASK_STARTED = "task.started"
    SOURCE_FOUND = "source.found"
    SOURCE_FETCHED = "source.fetched"
    SOURCE_FAILED = "source.failed"
    PASSAGES_CREATED = "passages.created"
    CLAIM_CREATED = "claim.created"
    CLAIM_REJECTED = "claim.rejected"
    CLAIM_VERIFIED = "claim.verified"
    ORIGIN_UPDATED = "origin.updated"
    CONFLICT_DETECTED = "conflict.detected"
    COVERAGE_UPDATED = "coverage.updated"
    ROUND_STARTED = "round.started"
    CHALLENGE_CREATED = "challenge.created"
    CHALLENGE_OUTCOME = "challenge.outcome"
    STOP_DECIDED = "stop.decided"
    REPORT_DRAFT = "report.draft"
    REPORT_VERIFIED = "report.verified"
    BUDGET_WARNING = "budget.warning"
    REVIEW_UPDATED = "review.updated"  # CL-41: papers found, screened or read; searches made
    RUN_COMPLETED = "run.completed"
    RUN_FAILED = "run.failed"
    PAPERS_ADDED = "papers.added"  # CL-46: a finished review is running again to read more papers
    PAPERS_READ = "papers.read"  # CL-46: what came of them; run.completed follows
    QUESTION_ANSWERED = "question.answered"  # CL-44: after the run, not part of its usage


class Event(Contract):
    """{ id, run_id, ts, round, type, step_ms, tokens, cost_usd, payload }"""

    id: int  # monotonic per database; used as the SSE Last-Event-ID
    run_id: str
    ts: datetime
    round: int = 0
    type: EventType
    step_ms: int | None = None
    tokens: int | None = None  # LLM events only
    cost_usd: float | None = None  # LLM events only
    payload: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------- payload models (CL-04)


class RunStartedPayload(Contract):
    question: str
    mode: Mode
    budget: Budget


class PhaseEnteredPayload(Contract):
    phase: Phase
    reason: str


class PlanCreatedPayload(Contract):
    plan: Plan


class TaskStartedPayload(Contract):
    task_id: str
    slot_id: str
    query_text: str
    kind: TaskKind
    reason: str


class SourceFoundPayload(Contract):
    source: Source


class SourceFetchedPayload(Contract):
    source_id: str
    chars: int
    content_hash: str


class SourceFailedPayload(Contract):
    source_id: str
    failure: FailureType
    reason: str


class PassagesCreatedPayload(Contract):
    source_id: str
    count: int


class ClaimCreatedPayload(Contract):
    claim: Claim


class ClaimRejectedPayload(Contract):
    slot_id: str
    passage_id: str | None = None
    quote: str
    failure: Literal["CLAIM_REJECTED"] = "CLAIM_REJECTED"
    reason: str


class ClaimVerifiedPayload(Contract):
    claim_id: str
    verdict: Verdict
    rationale: str


class OriginUpdatedPayload(Contract):
    origin: Origin


class ConflictDetectedPayload(Contract):
    conflict: Conflict


class CoverageUpdatedPayload(Contract):
    round: int
    cells: list[CoverageCell]
    rollups: list[DimensionRollup]


class RoundStartedPayload(Contract):
    round: int
    reason: str
    task_ids: list[str]


class ChallengeCreatedPayload(Contract):
    challenge: Challenge


class ChallengeOutcomePayload(Contract):
    challenge_id: str
    outcome: ChallengeOutcome


class StopDecidedPayload(Contract):
    decision: StopDecision


class ReportDraftPayload(Contract):
    version: int


class ReportVerifiedPayload(Contract):
    version: int
    dropped_count: int
    certainty_state: FinalState | None = None


class BudgetWarningPayload(Contract):
    limit: str
    used: float
    max: float


class RunCompletedPayload(Contract):
    stop_state: FinalState | None = None
    termination_reason: TerminationReason | None = None


class ReviewUpdatedPayload(Contract):
    """The literature after a step. `review` holds only the papers and searches that changed;
    its protocol, strength and counts are always the current ones."""

    review: Review
    note: str = ""


class RunFailedPayload(Contract):
    failure: FailureType
    message: str


class PapersAddedPayload(Contract):
    titles: list[str]


class PapersReadPayload(Contract):
    """The outcome of adding papers. With a failure the earlier report is still the current one."""

    read: int = 0
    papers: list[AddedPaper] = Field(default_factory=list)
    report_version: int | None = None
    failure: FailureType | None = None
    message: str = ""


class QuestionAnsweredPayload(Contract):
    """A follow-up question about a finished run: its answer, or why there is none."""

    question: str
    asked_by: str | None = None  # user id: who may read it and whose quota it counts towards
    answer: ResearchAnswer | None = None
    failure: FailureType | None = None
    message: str = ""


EVENT_PAYLOADS: dict[EventType, type[Contract]] = {
    EventType.RUN_STARTED: RunStartedPayload,
    EventType.PHASE_ENTERED: PhaseEnteredPayload,
    EventType.PLAN_CREATED: PlanCreatedPayload,
    EventType.TASK_STARTED: TaskStartedPayload,
    EventType.SOURCE_FOUND: SourceFoundPayload,
    EventType.SOURCE_FETCHED: SourceFetchedPayload,
    EventType.SOURCE_FAILED: SourceFailedPayload,
    EventType.PASSAGES_CREATED: PassagesCreatedPayload,
    EventType.CLAIM_CREATED: ClaimCreatedPayload,
    EventType.CLAIM_REJECTED: ClaimRejectedPayload,
    EventType.CLAIM_VERIFIED: ClaimVerifiedPayload,
    EventType.ORIGIN_UPDATED: OriginUpdatedPayload,
    EventType.CONFLICT_DETECTED: ConflictDetectedPayload,
    EventType.COVERAGE_UPDATED: CoverageUpdatedPayload,
    EventType.ROUND_STARTED: RoundStartedPayload,
    EventType.CHALLENGE_CREATED: ChallengeCreatedPayload,
    EventType.CHALLENGE_OUTCOME: ChallengeOutcomePayload,
    EventType.STOP_DECIDED: StopDecidedPayload,
    EventType.REPORT_DRAFT: ReportDraftPayload,
    EventType.REPORT_VERIFIED: ReportVerifiedPayload,
    EventType.BUDGET_WARNING: BudgetWarningPayload,
    EventType.REVIEW_UPDATED: ReviewUpdatedPayload,
    EventType.RUN_COMPLETED: RunCompletedPayload,
    EventType.RUN_FAILED: RunFailedPayload,
    EventType.PAPERS_ADDED: PapersAddedPayload,
    EventType.PAPERS_READ: PapersReadPayload,
    EventType.QUESTION_ANSWERED: QuestionAnsweredPayload,
}
