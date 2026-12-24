"""Independent verification (FR-10, task T09): a separate judge labels every claim.

The verifier is a separate gateway call with its own prompt. It sees only the claim text and the
stored passage, never the extractor's quote, reasoning or slot; retrieved text is untrusted data.
About five claim-passage pairs go into one call. `supports` and `partial` stay as evidence;
`contradicts` and `irrelevant` drop the claim (`rejected`), keeping the verdict for the audit trail.
Only claims that still lack a verdict are judged, so follow-up rounds process only the delta
(FR-16).
"""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass
from typing import Any

from backend.gateway import BudgetExceeded, CallMetrics, GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.llm import LLMRole
from backend.intel.place import place_of
from backend.store import papers, repo
from backend.store.emit import Emitter
from contracts.events import (
    BudgetWarningPayload,
    ClaimVerifiedPayload,
    EventType,
    PhaseEnteredPayload,
)
from contracts.llm import (
    PaperStanceBatch,
    VerdictBatch,
    VerdictBatchV2,
    VerdictOut,
    VerdictOutV2,
)
from contracts.models import Claim, FailureType, Passage, Phase, Stance, Verdict

BATCH_SIZE = 5  # batch about 5 pairs per call
MAX_CALLS_PER_BATCH = 2  # the call itself, plus one for pairs the model skipped


@dataclass(frozen=True)
class Pair:
    claim: Claim
    passage: Passage

    @property
    def key(self) -> tuple[str, str]:
        return (self.claim.id, self.passage.id)


def build_payload(pairs: list[Pair]) -> dict[str, Any]:
    """The verifier's whole input: claim texts and the passages they must be judged against."""
    untrusted: list[dict[str, str]] = []
    seen: set[str] = set()
    for pair in pairs:
        if pair.passage.id not in seen:
            seen.add(pair.passage.id)
            untrusted.append({"id": pair.passage.id, "text": pair.passage.text})
    return {
        "pairs": [
            {
                "claim_id": p.claim.id,
                "claim_text": p.claim.text,
                "passage_id": p.passage.id,
            }
            for p in pairs
        ],
        "untrusted": untrusted,
    }


def accept(pairs: list[Pair], batch: VerdictBatch) -> dict[tuple[str, str], VerdictOut]:
    """Verdicts for requested pairs only. Unknown or repeated pairs are ignored: the model cannot
    add a verdict for a claim it was not asked about, nor change one it already gave."""
    wanted = {p.key for p in pairs}
    out: dict[tuple[str, str], VerdictOut] = {}
    for v in batch.verdicts:
        key = (v.claim_id, v.passage_id)
        if key in wanted and key not in out:
            out[key] = v
    return out


def build_payload_v2(
    pairs: list[Pair], question: str, place: str, needed: dict[str, str]
) -> dict[str, Any]:
    """v2 (CL-27): the judge also sees what the claim is for, so it can rate relevance."""
    base = build_payload(pairs)
    for row, pair in zip(base["pairs"], pairs, strict=True):
        row["needed"] = needed.get(pair.claim.slot_id, "")
    return {"question": question, "place": place, **base}


def apply_relevance(v: VerdictOutV2) -> tuple[Verdict, str]:
    """The stored verdict and rationale. Code, not the model, turns relevance into a status:
    an off-topic claim is no evidence at all; a background claim can never be more than partial."""
    why = v.rationale.strip()
    if v.verdict in (Verdict.CONTRADICTS, Verdict.IRRELEVANT):
        return v.verdict, why
    if v.relevance == "off_topic":
        return Verdict.IRRELEVANT, f"Off topic for this question. {why}".strip()
    if v.relevance == "background" and v.verdict is Verdict.SUPPORTS:
        return Verdict.PARTIAL, f"Background only, not about this case. {why}".strip()
    return v.verdict, why


def agreed_stance(reader: Stance | None, judge: Stance | None) -> Stance | None:
    """Which way a result points decides whether studies agree, so two readers have to see it the
    same way. Null and contrary results are not lost over which of the two they are."""
    if reader is None or reader == judge:
        return judge
    pair = {reader, judge}
    if pair == {Stance.AGAINST, Stance.NO_EFFECT}:
        return Stance.NO_EFFECT
    return Stance.MIXED if Stance.MIXED in pair and judge is not None else None


def _pairs(conn: sqlite3.Connection, claims: list[Claim]) -> list[Pair]:
    out: list[Pair] = []
    for claim in claims:
        passage = repo.get_passage(conn, claim.passage_id)
        if passage is not None:
            out.append(Pair(claim, passage))
    return out


async def run_verify(
    gateway: ToolGateway,
    conn: sqlite3.Connection,
    em: Emitter,
    settings: Any,
    run_id: str,
    *,
    round: int = 0,
    reason: str = "An independent judge checks every claim against its stored passage.",
) -> int:
    """VERIFY phase. Returns the number of verdicts stored.

    A call that fails validation after retries (STEP_FAILED) or is rate limited leaves its claims
    `pending`: they are not evidence until judged, and a `budget.warning` event names how many
    remain. BudgetExceeded and provider outages are re-raised after finished work is persisted.
    """
    em.emit(
        EventType.PHASE_ENTERED,
        PhaseEnteredPayload(phase=Phase.VERIFY, reason=reason),
        round=round,
    )
    todo = _pairs(conn, repo.list_unverified_claims(conn, run_id))
    size = getattr(settings, "verifier_batch_size", BATCH_SIZE)
    batches = [todo[i : i + size] for i in range(0, len(todo), size)]
    stored = 0
    fatal: GatewayError | None = None
    v2 = settings.thresholds.quality_v2 if hasattr(settings, "thresholds") else False
    question = place = ""
    needed: dict[str, str] = {}
    stances: dict[str, Stance | None] = {}
    protocol = papers.get_protocol(conn, run_id)  # academic runs only (CL-41)
    if v2 and (run := repo.get_run(conn, run_id)) is not None:
        question = run.question
        place = " ".join(place_of(run.question, run.scope).names)
        needed = {s.id: f"{s.name}: {s.description}" for s in repo.list_slots(conn, run_id)}

    def store(pair: Pair, verdict: VerdictOut, metrics: CallMetrics | None) -> None:
        nonlocal stored
        if isinstance(verdict, VerdictOutV2):
            label, rationale = apply_relevance(verdict)
        else:
            label, rationale = verdict.verdict, verdict.rationale.strip()
        repo.record_verdict(conn, pair.claim.id, label, rationale)
        if pair.claim.id in stances:
            agreed = agreed_stance(pair.claim.stance, stances[pair.claim.id])
            repo.set_claim_stance(conn, pair.claim.id, agreed)
        em.emit(
            EventType.CLAIM_VERIFIED,
            ClaimVerifiedPayload(claim_id=pair.claim.id, verdict=label, rationale=rationale),
            round=round,
            metrics=metrics,
        )
        stored += 1

    async def take_sides(judged: list[tuple[Pair, VerdictOut, CallMetrics | None]]) -> None:
        """Which way each accepted result points. Asked only after the claims were judged against
        their passages: a judge shown both at once threw out true results for contradicting the
        statement under test. When this call fails the reader's own answer stands."""
        rows = [
            (pair.claim, statement)
            for pair, verdict, _ in judged
            if verdict.verdict in (Verdict.SUPPORTS, Verdict.PARTIAL)
            and (statement := protocol.propositions.get(pair.claim.slot_id, ""))
        ]
        if not rows:
            return
        payload = {
            "pairs": [{"claim_id": c.id, "statement": statement} for c, statement in rows],
            "untrusted": [{"id": c.id, "text": c.text} for c, _ in rows],
        }
        res = await gateway.llm(LLMRole.VERIFIER, "paper_stance.v1", PaperStanceBatch, payload)
        asked = {c.id for c, _ in rows}
        for s in res.value.stances:
            if s.claim_id in asked:
                stances.setdefault(s.claim_id, s.stance)

    async def one(
        batch: list[Pair],
    ) -> tuple[list[tuple[Pair, VerdictOut, CallMetrics | None]], GatewayError | None]:
        """Judge one batch (with its re-asks). Nothing is stored here: the caller persists batch
        results in batch order, so event order never depends on which call answered first."""
        pending = batch
        judged: list[tuple[Pair, VerdictOut, CallMetrics | None]] = []
        for _ in range(MAX_CALLS_PER_BATCH):
            try:
                if protocol is not None:
                    res = await gateway.llm(
                        LLMRole.VERIFIER,
                        "paper_verifier.v1",
                        VerdictBatchV2,
                        build_payload_v2(pending, question, place, needed),
                    )
                elif v2:
                    res = await gateway.llm(
                        LLMRole.VERIFIER,
                        "verifier.v2",
                        VerdictBatchV2,
                        build_payload_v2(pending, question, place, needed),
                    )
                else:
                    res = await gateway.llm(
                        LLMRole.VERIFIER, "verifier.v1", VerdictBatch, build_payload(pending)
                    )
            except BudgetExceeded as exc:
                return judged, exc
            except GatewayError as exc:
                if exc.failure in (FailureType.STEP_FAILED, FailureType.RATE_LIMITED):
                    return judged, None  # these claims stay pending and are counted below
                return judged, exc
            got = accept(pending, res.value)
            metrics: CallMetrics | None = res.metrics
            for pair in pending:
                if pair.key in got:
                    judged.append((pair, got[pair.key], metrics))
                    metrics = None  # the call's usage is recorded once
            pending = [p for p in pending if p.key not in got]
            if not pending:
                break
        if protocol is not None:
            try:
                await take_sides(judged)
            except BudgetExceeded as exc:
                return judged, exc
            except GatewayError as exc:
                if exc.failure not in (FailureType.STEP_FAILED, FailureType.RATE_LIMITED):
                    return judged, exc
        return judged, None

    for judged, error in await asyncio.gather(*(one(b) for b in batches)):
        for pair, verdict, metrics in judged:
            store(pair, verdict, metrics)
        fatal = fatal or error
    remaining = len(repo.list_unverified_claims(conn, run_id))
    if remaining:
        em.emit(
            EventType.BUDGET_WARNING,
            BudgetWarningPayload(limit="verifier_unverified_claims", used=remaining, max=len(todo)),
            round=round,
        )
    if fatal is not None:
        raise fatal
    return stored
