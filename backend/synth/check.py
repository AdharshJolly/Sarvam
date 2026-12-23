"""Independent check of the written report (CL-36).

`report_verify` proves that every finding cites stored claims and states no number they lack. It
cannot see a sentence that misreads its claims, or one that calls a dispute open after a newer
claim says how it ended. A separate judge reads each finding next to every claim of its dimension,
and each sentence of the bottom line and summary next to all claims. Code acts on the verdicts: a
contradicted finding or summary sentence is removed; a finding whose facts the judge does not see is
kept as "limited evidence", because judges miss true support more often than they invent conflicts.
Removal needs a named fact that carries weight (CL-38): a blog alone cannot delete a finding, only
mark it contested. Everything removed is listed in the report's dropped sentences. If the judge
cannot run, the report is kept as it was and the run says the check did not happen.
"""

from __future__ import annotations

import asyncio
import re
import sqlite3
from dataclasses import dataclass, replace

from backend.gateway import GatewayError
from backend.gateway.core import REPORT_CHECK_PROMPT, ToolGateway
from backend.gateway.llm import LLMRole
from backend.store import repo
from backend.synth.report_verify import SENTENCE_END, VerifiedReport
from backend.synth.writer import weak_claim_ids
from contracts.llm import VerdictBatch, VerdictOut
from contracts.models import CertaintyLabel, Claim, Verdict

PAIRS_PER_CALL = 6
ALL = "ALL"
_DECIDING_FACT = re.compile(r"\s*(C\d+)\b")


@dataclass(frozen=True)
class Statement:
    key: str  # F1.. for findings, B1.. for the bottom line, S1.. for the summary
    text: str
    facts: str  # which block of facts it is judged against: a dimension id or ALL
    cites: tuple[str, ...] = ()


def fact_lines(conn: sqlite3.Connection, claims: list[Claim]) -> dict[str, str]:
    """One block of dated facts per dimension, and one with everything, oldest first."""
    dimension = {s.id: s.dimension_id for s in repo.list_slots(conn, claims[0].run_id)}
    rows: dict[str, list[tuple[str, str]]] = {ALL: []}
    for c in claims:
        psg = repo.get_passage(conn, c.passage_id)
        src = repo.get_source(conn, psg.source_id) if psg else None
        when = src.published_at.date().isoformat() if src and src.published_at else "undated"
        row = ("" if when == "undated" else when, f"{c.id} ({when}): {' '.join(c.text.split())}")
        rows[ALL].append(row)
        rows.setdefault(dimension.get(c.slot_id, ""), []).append(row)
    return {k: "\n".join(line for _, line in sorted(v)) for k, v in rows.items()}


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_END.split(text.strip()) if s.strip()]


def statements(report: VerifiedReport) -> list[Statement]:
    out: list[Statement] = []
    for section in report.sections:
        for f in section.findings:
            out.append(Statement(f"F{len(out) + 1}", f.text, section.dimension_id, f.claim_ids))
    for prefix, text in (("B", report.bottom_line), ("S", report.decision_summary)):
        out += [Statement(f"{prefix}{i}", s, ALL) for i, s in enumerate(sentences(text), 1)]
    return out


def carries(rationale: str, statement: Statement, weak: set[str], known: set[str]) -> bool:
    """May this contradiction remove the statement? Only when the fact it opens with is
    known and either not weak or cited by the statement (then it misreads its own source). Facts
    mentioned later do not count: a verdict decided by a weak page may name a strong one too."""
    m = _DECIDING_FACT.match(rationale)
    return bool(m and m[1] in known and (m[1] not in weak or m[1] in statement.cites))


def apply_verdicts(
    report: VerifiedReport, verdicts: dict[str, Verdict], disputed: frozenset[str] = frozenset()
) -> VerifiedReport:
    """Remove what the judge found wrong. Pure. A statement without a verdict is kept. `disputed`:
    contradicted, but by nothing that carries weight; such a finding is kept, marked contested."""
    dropped = list(report.dropped)
    n = 0
    sections = []
    for section in report.sections:
        kept = []
        for f in section.findings:
            n += 1
            verdict = verdicts.get(f"F{n}")
            if f"F{n}" in disputed:
                kept.append(replace(f, certainty=CertaintyLabel.CONTESTED))
            elif verdict is Verdict.CONTRADICTS:
                dropped.append(f.text)
            elif (
                verdict in (Verdict.IRRELEVANT, Verdict.PARTIAL)
                and f.certainty is CertaintyLabel.SUPPORTED
            ):  # goes further than its facts, or the judge cannot place it
                kept.append(replace(f, certainty=CertaintyLabel.SINGLE_ORIGIN))
            else:
                kept.append(f)
        if kept:
            sections.append(replace(section, findings=tuple(kept)))

    def prose(prefix: str, text: str) -> str:
        kept = []
        for i, s in enumerate(sentences(text), 1):
            key = f"{prefix}{i}"
            if verdicts.get(key) is Verdict.CONTRADICTS and key not in disputed:
                dropped.append(s)
            else:
                kept.append(s)
        return " ".join(kept)

    return replace(
        report,
        sections=sections,
        bottom_line=prose("B", report.bottom_line),
        decision_summary=prose("S", report.decision_summary),
        dropped=dropped,
    )


async def check_report(
    gateway: ToolGateway, conn: sqlite3.Connection, report: VerifiedReport, claims: list[Claim]
) -> tuple[VerifiedReport, int]:
    """The report without its wrong statements, and how many statements could not be judged."""
    todo = statements(report)
    if not claims or not todo:
        return report, 0
    facts = fact_lines(conn, claims)
    weak = weak_claim_ids(conn, claims)
    known = {c.id for c in claims}
    batches: list[list[Statement]] = []
    for block in dict.fromkeys(s.facts for s in todo):
        same = [s for s in todo if s.facts == block]
        batches += [same[i : i + PAIRS_PER_CALL] for i in range(0, len(same), PAIRS_PER_CALL)]

    async def judge(batch: list[Statement]) -> dict[str, VerdictOut]:
        block = batch[0].facts
        payload = {
            "pairs": [
                {
                    "claim_id": s.key,
                    "claim_text": s.text,
                    "passage_id": block,
                    **({"cites": list(s.cites)} if s.cites else {}),
                }
                for s in batch
            ],
            "untrusted": [{"id": block, "text": facts.get(block, "")}],
        }
        try:
            res = await gateway.llm(LLMRole.VERIFIER, REPORT_CHECK_PROMPT, VerdictBatch, payload)
        except GatewayError:  # budget, outage or bad output: these statements stay unjudged
            return {}
        asked = {s.key for s in batch}
        return {v.claim_id: v for v in res.value.verdicts if v.claim_id in asked}

    verdicts: dict[str, VerdictOut] = {}
    for _ in range(2):  # a judge sometimes skips statements: ask once more for those
        left = [[s for s in b if s.key not in verdicts] for b in batches]
        for found in await asyncio.gather(*(judge(b) for b in left if b)):
            verdicts |= found
    disputed = frozenset(
        s.key
        for s in todo
        if (v := verdicts.get(s.key))
        and v.verdict is Verdict.CONTRADICTS
        and not carries(v.rationale, s, weak, known)
    )
    checked = apply_verdicts(report, {k: v.verdict for k, v in verdicts.items()}, disputed)
    # A summary sentence has no label to carry the doubt, so it counts as not judged.
    open_prose = sum(s.key in disputed and not s.key.startswith("F") for s in todo)
    return checked, sum(s.key not in verdicts for s in todo) + open_prose
