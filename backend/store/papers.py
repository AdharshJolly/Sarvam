"""Stored papers, searches and the review protocol of academic runs (CL-41)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field

from backend.store.ids import next_id
from contracts.models import Paper, ReviewProtocol, SearchRecord


@dataclass
class StoredPaper:
    paper: Paper
    abstract: str = ""
    routes: list[str] = field(default_factory=list)
    refs: list[str] = field(default_factory=list)


_NOT_IN_RECORD = {"id", "run_id", "source_id"}


def _load(row: sqlite3.Row) -> StoredPaper:
    record = json.loads(row["record_json"])
    paper = Paper(id=row["id"], run_id=row["run_id"], source_id=row["source_id"], **record)
    return StoredPaper(
        paper, row["abstract"], json.loads(row["routes_json"]), json.loads(row["refs_json"])
    )


def _values(sp: StoredPaper) -> tuple:
    record = sp.paper.model_dump_json(exclude=_NOT_IN_RECORD)
    return sp.paper.source_id, record, sp.abstract, json.dumps(sp.routes), json.dumps(sp.refs)


def insert_paper(conn: sqlite3.Connection, run_id: str, sp: StoredPaper) -> StoredPaper:
    """Store a new paper; its id is assigned here, whatever `sp.paper.id` says."""
    wid = next_id(conn, "W")
    sp.paper = sp.paper.model_copy(update={"id": wid, "run_id": run_id})
    conn.execute(
        "INSERT INTO papers (id, run_id, source_id, record_json, abstract, routes_json, refs_json)"
        " VALUES (?,?,?,?,?,?,?)",
        (wid, run_id, *_values(sp)),
    )
    conn.commit()
    return sp


def save_paper(conn: sqlite3.Connection, sp: StoredPaper) -> None:
    conn.execute(
        "UPDATE papers SET source_id=?, record_json=?, abstract=?, routes_json=?, refs_json=?"
        " WHERE id=?",
        (*_values(sp), sp.paper.id),
    )
    conn.commit()


def list_papers(conn: sqlite3.Connection, run_id: str) -> list[StoredPaper]:
    rows = conn.execute("SELECT * FROM papers WHERE run_id=? ORDER BY rowid", (run_id,))
    return [_load(r) for r in rows]


def by_source(conn: sqlite3.Connection, run_id: str) -> dict[str, StoredPaper]:
    """The papers that were chosen for reading, by the id of their source."""
    return {p.paper.source_id: p for p in list_papers(conn, run_id) if p.paper.source_id}


def paper_of_source(conn: sqlite3.Connection, source_id: str) -> Paper | None:
    row = conn.execute("SELECT * FROM papers WHERE source_id=?", (source_id,)).fetchone()
    return _load(row).paper if row else None


def insert_search(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    round: int,
    provider: str,
    kind: str,
    query: str,
    ts: str,
    results: int,
    new_papers: int,
    failure: str | None = None,
) -> SearchRecord:
    cur = conn.execute(
        "INSERT INTO paper_searches (run_id, round, provider, kind, query, ts, results,"
        " new_papers, failure) VALUES (?,?,?,?,?,?,?,?,?)",
        (run_id, round, provider, kind, query, ts, results, new_papers, failure),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM paper_searches WHERE id=?", (cur.lastrowid,)).fetchone()
    return SearchRecord(**dict(row))


def list_searches(conn: sqlite3.Connection, run_id: str) -> list[SearchRecord]:
    rows = conn.execute("SELECT * FROM paper_searches WHERE run_id=? ORDER BY id", (run_id,))
    return [SearchRecord(**dict(r)) for r in rows]


def set_protocol(conn: sqlite3.Connection, run_id: str, protocol: ReviewProtocol) -> None:
    conn.execute("UPDATE runs SET protocol_json=? WHERE id=?", (protocol.model_dump_json(), run_id))
    conn.commit()


def get_protocol(conn: sqlite3.Connection, run_id: str) -> ReviewProtocol | None:
    row = conn.execute("SELECT protocol_json FROM runs WHERE id=?", (run_id,)).fetchone()
    return ReviewProtocol.model_validate_json(row[0]) if row and row[0] else None
