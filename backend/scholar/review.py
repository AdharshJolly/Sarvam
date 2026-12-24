"""The literature of a run as the reader sees it (CL-41): built from the stored rows every time."""

from __future__ import annotations

import sqlite3

from backend.scholar.find import excluded_counts
from backend.scholar.judge import assess
from backend.store import papers as shelf_store
from backend.store import repo
from contracts.models import ReadDepth, Review, ReviewCounts, Screening, SourceStatus


def cited_papers(conn: sqlite3.Connection, run_id: str) -> list[str]:
    """Ids of the papers the current report cites, in the order it cites them."""
    from backend.synth.render import CITATION

    report = repo.build_report_view(conn, run_id)
    if report is None:
        return []
    paper_of = {sid: sp.paper.id for sid, sp in shelf_store.by_source(conn, run_id).items()}
    out: dict[str, None] = {}
    for cid in CITATION.findall(report.markdown):
        claim = repo.get_claim(conn, cid)
        passage = repo.get_passage(conn, claim.passage_id) if claim else None
        if passage and passage.source_id in paper_of:
            out[paper_of[passage.source_id]] = None
    return list(out)


def build_review(conn: sqlite3.Connection, run_id: str) -> Review:
    papers = [sp.paper for sp in shelf_store.list_papers(conn, run_id)]
    searches = shelf_store.list_searches(conn, run_id)
    failed = {
        s.id
        for s in repo.list_sources(conn, run_id)
        if s.status in (SourceStatus.SOURCE_UNAVAILABLE, SourceStatus.SOURCE_EMPTY)
    }
    included = [p for p in papers if p.screening is Screening.INCLUDED]
    reasons = excluded_counts(papers)
    return Review(
        protocol=shelf_store.get_protocol(conn, run_id),
        papers=papers,
        searches=searches,
        strength=assess(conn, run_id),
        counts=ReviewCounts(
            found=sum(s.results for s in searches),
            unique=len(papers),
            excluded=sum(reasons.values()),
            excluded_reasons=reasons,
            relevant_not_read=sum(p.screening is Screening.RELEVANT for p in papers),
            not_retrieved=sum(p.source_id in failed for p in included),
            read_full_text=sum(p.read_depth is ReadDepth.FULL_TEXT for p in included),
            read_abstract=sum(p.read_depth is ReadDepth.ABSTRACT_ONLY for p in included),
            cited=len(cited_papers(conn, run_id)),
        ),
    )
