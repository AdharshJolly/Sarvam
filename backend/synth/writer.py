"""Writer v0 (task T07): an LLM drafts findings from verified claims; code enforces that
every finding cites only stored, eligible claims. The full sentence and number verifier, certainty
labels and "System inference" handling are T15 (M1) and intentionally not built here.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from backend.gateway import CallMetrics, GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.llm import LLMRole
from backend.intel.deadlines import find_disputes, published_dates
from backend.pipeline import trust
from backend.store import repo
from contracts.llm import ReportDraft, ReportDraftV2, ReportFindingDraft, ReportSectionDraft
from contracts.models import Claim, Dimension, EvidenceSlot, Run, Source

NO_CLAIMS_SUMMARY = (
    "No claims survived quote verification, so this report contains no findings. "
    "The run did not gather citable evidence for the question."
)


def eligible_statuses() -> frozenset[str]:
    """Claim statuses the writer may use (FR-18): claims an independent judge kept as
    evidence. `contested` claims sit in an open conflict and are cited as contested. `pending`
    (not yet judged) and `rejected` claims never reach the writer (decision B-21)."""
    return frozenset({"supported", "partial", "contested"})


def eligible_claims(conn: sqlite3.Connection, run_id: str) -> list[Claim]:
    return [
        c
        for c in repo.list_claims(conn, run_id)
        if c.status.value in eligible_statuses() and c.quote_verified
    ]


@dataclass
class WriterResult:
    draft: ReportDraft
    dropped: list[str]
    metrics: CallMetrics | None
    degraded_reason: str | None = None  # set when the LLM narrative could not be produced


def deterministic_draft(
    claims: list[Claim],
    slots: dict[str, EvidenceSlot],
    summary: str,
) -> ReportDraft:
    """Evidence-only report: each eligible claim is one finding citing itself. Used when there are
    no claims to narrate or the writer could not run (budget, outage)."""
    by_dim: dict[str, list[ReportFindingDraft]] = {}
    for c in claims:
        dim = slots[c.slot_id].dimension_id if c.slot_id in slots else ""
        by_dim.setdefault(dim, []).append(ReportFindingDraft(text=c.text, claim_ids=[c.id]))
    sections = [
        ReportSectionDraft(dimension_id=d, heading="Evidence", findings=f)
        for d, f in by_dim.items()
        if d
    ]
    return ReportDraft(decision_summary=summary, sections=sections)


def same_fact(text: str) -> str:
    """Key under which two claim texts are the same statement (case, spacing, punctuation)."""
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def merge_duplicates(rows: list[dict]) -> list[dict]:
    """One writer row per fact; the other claim ids stating it are listed in `same_as`."""
    out: dict[tuple[str, str], dict] = {}
    for row in rows:
        key = (row["dimension_id"], same_fact(row["text"]))
        if key in out:
            out[key].setdefault("same_as", []).append(row["id"])
            out[key]["source_tier"] = min(out[key]["source_tier"], row["source_tier"])
            if row.get("published"):
                out[key]["published"] = max(out[key]["published"] or "", row["published"])
            if row.get("evidence") == "strong":
                out[key]["evidence"] = "strong"
        else:
            out[key] = dict(row)
    return list(out.values())


def _gaps(conn: sqlite3.Connection, run_id: str, *, why: bool = False) -> list[dict]:
    latest = max((c.round for c in repo.list_coverage(conn, run_id)), default=0)
    slots = {s.id: s for s in repo.list_slots(conn, run_id)}
    return [
        {
            "slot": slots[c.slot_id].name,
            "state": c.state.value,
            "critical": slots[c.slot_id].critical,
            **({"why": c.reason} if why else {}),
        }
        for c in repo.list_coverage(conn, run_id, round=latest)
        if c.state.value != "GREEN" and c.slot_id in slots
    ]


def clean_draft(
    draft: ReportDraft, claims: list[Claim], dimensions: list[Dimension]
) -> tuple[ReportDraft, list[str]]:
    """Drop findings with no claim ids, unknown claim ids or an unknown dimension. Deterministic."""
    known_claims = {c.id for c in claims}
    known_dims = {d.id for d in dimensions}
    dropped: list[str] = []
    sections: list[ReportSectionDraft] = []
    for section in draft.sections:
        kept: list[ReportFindingDraft] = []
        for finding in section.findings:
            ids = list(dict.fromkeys(finding.claim_ids))
            text = finding.text.strip()
            if (
                not text
                or not ids
                or any(i not in known_claims for i in ids)
                or section.dimension_id not in known_dims
            ):
                dropped.append(text or "(empty finding)")
                continue
            kept.append(ReportFindingDraft(text=text, claim_ids=ids))
        if kept:
            sections.append(
                ReportSectionDraft(
                    dimension_id=section.dimension_id,
                    heading=section.heading.strip() or "Findings",
                    findings=kept,
                )
            )
    update = {"decision_summary": draft.decision_summary.strip(), "sections": sections}
    return draft.model_copy(update=update), dropped


def weak_claim_ids(conn: sqlite3.Connection, claims: list[Claim]) -> set[str]:
    """Claims whose source cannot vouch for them (CL-32): a blog, a vendor, a report shop."""
    out: set[str] = set()
    for c in claims:
        psg = repo.get_passage(conn, c.passage_id)
        src = repo.get_source(conn, psg.source_id) if psg else None
        if src is None or not trust.carries_weight(
            src.source_type.value, src.authority_tier, src.domain, c.text
        ):
            out.add(c.id)
    return out


def _challenge_rows(conn: sqlite3.Connection, run_id: str) -> list[dict]:
    return [
        {"attack": c.attack, "outcome": c.outcome.value if c.outcome else "not completed"}
        for c in repo.list_challenges(conn, run_id)
    ]


def fill_open_questions(draft: ReportDraft, gaps: list[dict]) -> ReportDraft:
    """The writer sometimes returns no open questions although points are still weak. Code then
    lists the weakest points, critical ones first, so the reader always sees what to check."""
    if getattr(draft, "open_questions", None) or not gaps:
        return draft
    worst = sorted(gaps, key=lambda g: (not g["critical"], g["state"] != "RED"))[:4]
    return draft.model_copy(
        update={"open_questions": [f"{g['slot']}: find a stronger source." for g in worst]}
    )


async def write_draft(
    gateway: ToolGateway,
    conn: sqlite3.Connection,
    run: Run,
    claims: list[Claim],
    *,
    wrap_up_note: str | None = None,
    v2: bool = False,
    trusted: bool = False,
) -> WriterResult:
    slots = {s.id: s for s in repo.list_slots(conn, run.id)}
    dims = repo.list_dimensions(conn, run.id)
    if not claims:
        return WriterResult(ReportDraft(decision_summary=NO_CLAIMS_SUMMARY), [], None)
    dim_name = {d.id: d.name for d in dims}
    tiers: dict[str, int] = {}
    published: dict[str, str | None] = {}
    for c in claims:
        psg = repo.get_passage(conn, c.passage_id)
        src: Source | None = repo.get_source(conn, psg.source_id) if psg else None
        tiers[c.id] = src.authority_tier if src else 3
        published[c.id] = src.published_at.date().isoformat() if src and src.published_at else None
    payload = {
        "question": run.question,
        "scope": run.scope.model_dump(),
        "dimensions": [{"id": d.id, "name": d.name} for d in dims],
        "claims": [
            {
                "id": c.id,
                "dimension_id": slots[c.slot_id].dimension_id if c.slot_id in slots else "",
                "dimension": dim_name.get(slots[c.slot_id].dimension_id, "")
                if c.slot_id in slots
                else "",
                "slot_id": c.slot_id,
                "text": c.text,
                "source_tier": tiers[c.id],
            }
            for c in claims
        ],
    }
    prompt, schema = "writer.v1", ReportDraft
    if v2:
        prompt, schema = "writer.v2", ReportDraftV2
        if trusted:
            prompt = "writer.v5"
            weak = weak_claim_ids(conn, claims)
            for row in payload["claims"]:
                row["evidence"] = "weak" if row["id"] in weak else "strong"
                row["published"] = published[row["id"]]
            payload["challenges"] = _challenge_rows(conn, run.id)
            payload["date_disagreements"] = [
                d.sentence() for d in find_disputes(claims, published_dates(conn, claims), weak)
            ]
        payload["claims"] = merge_duplicates(payload["claims"])
        payload["gaps"] = _gaps(conn, run.id, why=trusted)
    try:
        res = await gateway.llm(LLMRole.WRITER, prompt, schema, payload)
    except GatewayError as exc:
        reason = f"{exc.failure.value}: {exc.message or 'writer unavailable'}"
        summary = (
            "The narrative summary could not be written "
            f"({reason}). The verified claims are listed below by dimension."
        )
        if wrap_up_note:
            summary = f"{wrap_up_note} {summary}"
        return WriterResult(deterministic_draft(claims, slots, summary), [], None, reason)
    draft, dropped = clean_draft(res.value, claims, dims)
    if v2 and trusted:
        draft = fill_open_questions(draft, payload["gaps"])
    return WriterResult(draft, dropped, res.metrics)
