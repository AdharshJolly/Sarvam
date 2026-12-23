"""Quote guard and claim extraction (FR-08, FR-09, 9.3, 9.4, task T06).

Every claim carries a passage id and a verbatim quote that code proves occurs in that stored
passage. Failing claims are discarded and logged as `claim.rejected` events only (decision D6).
"""

from __future__ import annotations

import asyncio
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from typing import Any

from rapidfuzz import fuzz

from backend.gateway import BudgetExceeded, CallMetrics, GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.llm import LLMRole
from backend.pipeline.dates import lost_hedge
from backend.pipeline.discover import STOP_WORDS
from backend.pipeline.extract import rank_passages, slot_query_tokens
from backend.store import repo
from backend.store.emit import Emitter
from contracts.config import Settings
from contracts.events import (
    BudgetWarningPayload,
    ClaimCreatedPayload,
    ClaimRejectedPayload,
    EventType,
    PhaseEnteredPayload,
)
from contracts.llm import ClaimDraft, ClaimList
from contracts.models import EvidenceSlot, FailureType, Passage, Phase

MIN_QUOTE_WORDS = 4
MAX_CLAIMS_PER_CALL = 6
MAX_SLOTS_PER_SOURCE = 3  # own slot first, then the best-scoring others (decision B-14)
STEP_FAILURE_WARNING_AT = 3

_CHAR_MAP = str.maketrans(
    {
        "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
        "“": '"', "”": '"', "„": '"', "″": '"',
        "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-",
        "―": "-", "−": "-",
    }
)  # fmt: skip
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


@dataclass(frozen=True)
class QuoteMatch:
    ok: bool
    start: int | None = None  # offsets in the ORIGINAL passage text
    end: int | None = None
    method: str = ""  # "exact" | "fuzzy"
    reason: str = ""  # why it failed: quote_too_short | quote_not_in_passage


def _normalise_with_map(text: str) -> tuple[str, list[int]]:
    """NFKC, lowercase, ASCII quotes and dashes, collapsed whitespace; plus an index map from each
    normalised character back to its position in the original text."""
    chars: list[str] = []
    index: list[int] = []
    for i, original in enumerate(text):
        for c in unicodedata.normalize("NFKC", original).lower().translate(_CHAR_MAP):
            if c.isspace():
                if chars and chars[-1] != " ":
                    chars.append(" ")
                    index.append(i)
            else:
                chars.append(c)
                index.append(i)
    while chars and chars[-1] == " ":
        chars.pop()
        index.pop()
    return "".join(chars), index


def normalise(text: str) -> str:
    return _normalise_with_map(text)[0]


def _numbers(text: str) -> set[str]:
    return {m.group().replace(",", "").rstrip(".") for m in _NUMBER.finditer(text)}


def quote_in_passage(quote: str, passage_text: str, fuzzy: float = 0.95) -> QuoteMatch:
    """Exact substring or fuzzy partial ratio >= `fuzzy` on normalised text.

    Two additions that only ever reject more: a quote under 4 words is refused, and a fuzzy match
    must contain every number the quote states (one altered digit scores ~0.97 on a short quote).
    """
    if len(quote.split()) < MIN_QUOTE_WORDS:
        return QuoteMatch(False, reason="quote_too_short")
    qn = normalise(quote)
    pn, index = _normalise_with_map(passage_text)
    if not qn or not pn:
        return QuoteMatch(False, reason="quote_not_in_passage")
    pos = pn.find(qn)
    if pos != -1:
        return QuoteMatch(True, index[pos], index[pos + len(qn) - 1] + 1, "exact")
    if len(qn) > len(pn):
        ratio = fuzz.ratio(qn, pn) / 100
        span = (0, len(pn))
    else:
        al = fuzz.partial_ratio_alignment(qn, pn)
        ratio = al.score / 100
        span = (al.dest_start, al.dest_end)
    if ratio >= fuzzy and span[1] > span[0] and _numbers(qn) <= _numbers(pn):
        return QuoteMatch(True, index[span[0]], index[span[1] - 1] + 1, "fuzzy")
    return QuoteMatch(False, reason="quote_not_in_passage")


def locate_quote(quote: str, passage_text: str) -> tuple[int, int] | None:
    """Character offsets of the quote inside the original passage text, or None."""
    m = quote_in_passage(quote, passage_text)
    return (m.start, m.end) if m.ok and m.start is not None and m.end is not None else None


# ---------------------------------------------------------------- extraction


def validate_draft(
    draft: ClaimDraft, slot: EvidenceSlot, passages: dict[str, Passage], fuzzy: float
) -> str | None:
    """Reason string when the claim must be rejected, else None. Deterministic."""
    passage = passages.get(draft.passage_id)
    if passage is None:
        return "unknown_passage"
    if not draft.text.strip():
        return "empty_claim_text"
    match = quote_in_passage(draft.quote, passage.text, fuzzy)
    if not match.ok:
        return match.reason
    if draft.attribute is not None and draft.attribute not in slot.attributes:
        return "attribute_not_in_slot"
    numeric = draft.attribute is not None or draft.value is not None
    if numeric and (
        draft.attribute is None
        or draft.value is None
        or not (draft.entity and draft.entity.strip())
        or not (draft.unit and draft.unit.strip())
    ):
        return "numeric_claim_incomplete"
    return None


def _relevant_slots(
    slots: list[EvidenceSlot],
    own_slot_id: str | None,
    passages: list[Passage],
    k: int,
    min_other_overlap: int = 0,
) -> list[tuple[EvidenceSlot, list[Passage]]]:
    """Own slot first, then other slots whose passages share content words with the slot.

    `min_other_overlap` (B-35, 0 = off) is a floor on shared words for slots other than the
    source's own; the own slot only needs to share one word. A page the user added has no own
    slot (`own_slot_id` None, CL-20): it goes to the slots it shares the most words with, and the
    floor does not apply because the user chose the page.
    """
    pinned = own_slot_id is None
    out: list[tuple[int, int, EvidenceSlot, list[Passage]]] = []
    for order, slot in enumerate(slots):
        top = rank_passages(slot, passages, k)
        overlap = max((slot_overlap(slot, p) for p in top), default=0)
        is_own = slot.id == own_slot_id
        if overlap > 0 and (pinned or is_own or overlap >= min_other_overlap):
            rank = -overlap if pinned else (0 if is_own else 1)
            out.append((rank, order, slot, top))
    out.sort(key=lambda t: (t[0], t[1]))
    return [(s, top) for _, _, s, top in out[:MAX_SLOTS_PER_SOURCE]]


@dataclass(frozen=True)
class Batch:
    """One extractor call: one source, one or more (slot, ranked passages) entries."""

    entries: tuple[tuple[EvidenceSlot, tuple[Passage, ...]], ...]

    @property
    def passages(self) -> list[Passage]:
        """Unique passages in first-appearance order (slot order, then rank order)."""
        seen: dict[str, Passage] = {}
        for _, top in self.entries:
            for p in top:
                seen.setdefault(p.id, p)
        return list(seen.values())


def make_batches(relevant: list[tuple[EvidenceSlot, list[Passage]]], size: int) -> list[Batch]:
    """Split one source's relevant slots (already in deterministic order) into batches of `size`."""
    return [
        Batch(tuple((s, tuple(top)) for s, top in relevant[i : i + size]))
        for i in range(0, len(relevant), size)
    ]


def batch_payload(batch: Batch, *, legacy: bool) -> dict[str, Any]:
    """LLM payload. `legacy` is the exact pre-batching single-slot shape (batch size 1)."""
    if legacy:
        ((slot, top),) = batch.entries
        return {
            "slot": {
                "id": slot.id,
                "name": slot.name,
                "description": slot.description,
                "attributes": slot.attributes,
            },
            "allowed_attributes": slot.attributes,
            "passage_ids": [p.id for p in top],
            "untrusted": [{"id": p.id, "text": p.text} for p in top],
        }
    return {
        "slots": [
            {
                "id": slot.id,
                "name": slot.name,
                "description": slot.description,
                "allowed_attributes": slot.attributes,
                "passage_ids": [p.id for p in top],
            }
            for slot, top in batch.entries
        ],
        "untrusted": [{"id": p.id, "text": p.text} for p in batch.passages],
    }


def slot_overlap(slot: EvidenceSlot, passage: Passage) -> int:
    """Content words the slot's search words share with the passage."""
    query = set(slot_query_tokens(slot)) - STOP_WORDS
    return len(query & set(re.findall(r"\w+", passage.text.lower())))


def validate_batch_draft(
    draft: ClaimDraft, batch: Batch, fuzzy: float, cross_slot_min_overlap: int = 0
) -> tuple[EvidenceSlot | None, str | None]:
    """Slot the claim belongs to and a rejection reason (None when valid). Deterministic.

    The claim's own `slot_id` must be in the batch and its passage must be one of the passages
    ranked for THAT slot, or (CL-23, `cross_slot_min_overlap` > 0) another passage of the batch
    that shares at least that many slot words. The remaining checks (quote guard, attributes) use
    that slot.
    """
    by_slot = {slot.id: (slot, top) for slot, top in batch.entries}
    if draft.slot_id not in by_slot:
        return None, "slot_not_in_batch"
    slot, top = by_slot[draft.slot_id]
    unique = {p.id: p for p in batch.passages}
    if draft.passage_id in unique and draft.passage_id not in {p.id for p in top}:
        allowed = cross_slot_min_overlap > 0 and (
            slot_overlap(slot, unique[draft.passage_id]) >= cross_slot_min_overlap
        )
        if not allowed:
            return slot, "passage_not_allowed_for_slot"
    return slot, validate_draft(draft, slot, unique, fuzzy)


async def run_claims(
    gateway: ToolGateway,
    conn: sqlite3.Connection,
    em: Emitter,
    settings: Settings,
    run_id: str,
    *,
    round: int = 0,
    reason: str = "Extracting quote-verified claims from the stored passages.",
    only: list[tuple[EvidenceSlot, list[Passage]]] | None = None,
) -> int:
    """CLAIMS phase. Returns the number of claims stored.

    One extractor call per (source, relevant slot); with `extractor_batch_size` > 1, up to that many
    slots of the same source share one call. A call that fails validation after retries
    (STEP_FAILED) or is rate limited is skipped and the run continues. BudgetExceeded and provider
    outages (BLOCKED) are re-raised after finished work has been persisted.

    `only` (CL-35) reads just these (slot, passages) pairs instead of the round's new sources.
    """
    t = settings.thresholds
    size = settings.extractor_batch_size
    legacy = size == 1
    em.emit(
        EventType.PHASE_ENTERED,
        PhaseEnteredPayload(phase=Phase.CLAIMS, reason=reason),
        round=round,
    )
    slots = repo.list_slots(conn, run_id)
    run = repo.get_run(conn, run_id)
    question = run.question if run else ""
    tasks = repo.list_tasks(conn, run_id)
    task_slot = {task.id: task.slot_id for task in tasks}
    task_round = {task.id: task.round for task in tasks}
    jobs: list[Batch] = []
    if only is not None:
        jobs = [Batch(((slot, tuple(passages)),)) for slot, passages in only if passages]
    for source in repo.list_sources(conn, run_id, status="fetched") if only is None else []:
        if task_round.get(source.task_id or "", 0) != round:
            continue  # delta only (FR-16): earlier rounds' sources were already processed
        passages = repo.list_passages(conn, source.id)
        if not passages:
            continue
        # No task: the user added the page (CL-20). A task that is not stored keeps the old "".
        own_slot = None if source.task_id is None else task_slot.get(source.task_id, "")
        relevant = _relevant_slots(
            slots, own_slot, passages, t.passages_per_slot_source, t.extractor_min_overlap
        )
        jobs.extend(make_batches(relevant, size))

    stored = failures = 0
    fatal: GatewayError | None = None
    seen = {(c.slot_id, c.passage_id, c.quote) for c in repo.list_claims(conn, run_id)}

    async def call(batch: Batch):
        meta = {
            "batch_size": size,
            "batch_slots": len(batch.entries),
            "batch_passages": len(batch.passages),
        }
        payload = batch_payload(batch, legacy=legacy)
        prompt = "extractor.v1"
        if t.quality_v2:
            prompt, payload = "extractor.v2", {"question": question, **payload}
        return await gateway.llm(LLMRole.EXTRACTOR, prompt, ClaimList, payload, meta=meta)

    def persist(batch: Batch, res) -> None:
        nonlocal stored, failures, fatal
        if isinstance(res, BudgetExceeded):
            fatal = fatal or res
            return
        if isinstance(res, GatewayError):
            if res.failure in (FailureType.STEP_FAILED, FailureType.RATE_LIMITED):
                failures += 1
                return
            fatal = fatal or res
            return
        if isinstance(res, BaseException):
            raise res
        metrics: CallMetrics | None = res.metrics
        per_slot: dict[str, int] = {}
        for draft in res.value.claims[: MAX_CLAIMS_PER_CALL * len(batch.entries)]:
            # the cap is per slot (legacy: the one slot); over-cap drafts are dropped unvalidated
            per_slot[draft.slot_id] = per_slot.get(draft.slot_id, 0) + 1
            if not legacy and per_slot[draft.slot_id] > MAX_CLAIMS_PER_CALL:
                continue
            if legacy:
                ((slot, top),) = batch.entries
                why = validate_draft(draft, slot, {p.id: p for p in top}, t.quote_fuzzy_ratio)
                claim_slot_id, known = slot.id, {p.id for p in top}
            else:
                _, why = validate_batch_draft(
                    draft, batch, t.quote_fuzzy_ratio, t.cross_slot_min_overlap
                )
                claim_slot_id, known = draft.slot_id, {p.id for p in batch.passages}
            if why is not None:
                em.emit(
                    EventType.CLAIM_REJECTED,
                    ClaimRejectedPayload(
                        slot_id=claim_slot_id,
                        passage_id=draft.passage_id if draft.passage_id in known else None,
                        quote=draft.quote,
                        reason=why,
                    ),
                    round=round,
                    metrics=metrics,
                )
                metrics = None  # the call's usage is recorded once
                continue
            key = (claim_slot_id, draft.passage_id, draft.quote)
            if key in seen:
                continue
            seen.add(key)
            text = draft.text.strip()
            hedge = lost_hedge(text, draft.quote) if t.trusted_sources else None
            if hedge:
                # The source hedged and the claim did not (CL-36). Only the hedge is named:
                # claims reach other prompts as our own words, so page text may not ride in them.
                text = f"The source hedges this ({hedge[:40].lower()}): {text}"
            claim = repo.insert_claim(
                conn,
                run_id,
                slot_id=claim_slot_id,
                text=text,
                quote=draft.quote,
                passage_id=draft.passage_id,
                round=round,
                entity=draft.entity,
                attribute=draft.attribute,
                value_num=draft.value,
                unit=draft.unit,
                period=draft.period,
                quote_verified=True,
            )
            em.emit(
                EventType.CLAIM_CREATED,
                ClaimCreatedPayload(claim=claim),
                round=round,
                metrics=metrics,
            )
            metrics = None
            stored += 1

    # LLM calls run concurrently; claims are stored and emitted in job order afterwards, so claim
    # ids and duplicate handling never depend on completion order (replay fidelity, FR-26).
    results = await asyncio.gather(*(call(b) for b in jobs), return_exceptions=True)
    for batch, res in zip(jobs, results, strict=True):
        persist(batch, res)
    if failures >= STEP_FAILURE_WARNING_AT:
        em.emit(
            EventType.BUDGET_WARNING,
            BudgetWarningPayload(limit="extractor_step_failures", used=failures, max=len(jobs)),
            round=round,
        )
    if fatal is not None:
        raise fatal
    return stored
