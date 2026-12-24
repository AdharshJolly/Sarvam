"""Adding papers to a finished review (CL-46).

A person who sees that a paper is missing should not have to start again. The papers they name, link
to or upload are read by the same steps as in a run (fetch, split, read, verify, analyse), and the
review is written again from everything stored. No search is made. The earlier report stays in place
until a new one has passed every check, so an attempt that fails leaves the review as it was.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import sqlite3
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from backend.controller import (
    RunHandle,
    RunnerDeps,
    academic_settings,
    build_gateway,
)
from backend.gateway import BudgetExceeded, BudgetWarning, GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.scholar import PaperRecord, clean_arxiv
from backend.intel.analyze import run_analyze
from backend.intel.stop import (
    criteria_met,
    final_decision,
    latest_round,
    open_conflict_count,
    stop_cells,
)
from backend.intel.verify import run_verify
from backend.pipeline.discover import canonicalize_url
from backend.scholar.find import RETRACTED, Shelf, _check, _words, record_for_link
from backend.scholar.identify import identifier_in, title_words
from backend.scholar.read import publish, run_fetch, run_read, run_split, store_text
from backend.scholar.text import FULL_TEXT_WORDS, Block, is_this_paper, passages_of
from backend.scholar.write import synthesize_review
from backend.store import papers as shelf_store
from backend.store import repo
from backend.store.db import connect
from backend.store.emit import Emitter
from backend.store.events import read_events
from backend.store.papers import StoredPaper
from contracts.config import Settings
from contracts.events import (
    BudgetWarningPayload,
    EventType,
    PapersReadPayload,
    RunCompletedPayload,
    SourceFoundPayload,
    StopDecidedPayload,
)
from contracts.models import (
    AddedPaper,
    Budget,
    EvidenceSlot,
    FailureType,
    FoundBy,
    Paper,
    ReadDepth,
    Retraction,
    Run,
    Screening,
    SourceStatus,
    StopDecision,
    TerminationReason,
)

log = logging.getLogger(__name__)

GROW_BUDGET = Budget(
    max_searches=0,
    max_fetches=24,
    max_llm_calls=60,
    max_cost_usd=0.30,
    max_wall_seconds_soft=300,
    max_wall_seconds_hard=420,
    max_followup_rounds=0,
)
MAX_GROWTHS = 20  # per review
MAX_UNFINISHED = 5
MIN_UPLOAD_WORDS = 150  # less than this is a scan or a cover page
UNUSABLE = {Retraction.RETRACTED, Retraction.CONCERN}


@dataclass
class Upload:
    """A file the person supplied, already turned into text."""

    name: str
    blocks: list[Block]
    title: str = ""
    paper_id: str | None = None

    @property
    def text(self) -> str:
        return "\n".join(t for _, t in self.blocks)


@dataclass
class Growth:
    paper_ids: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    upload: Upload | None = None

    def titles(self, conn: sqlite3.Connection, run_id: str) -> list[str]:
        by_id = {p.paper.id: p.paper.title for p in shelf_store.list_papers(conn, run_id)}
        out = [by_id[i] for i in self.paper_ids if i in by_id] + list(self.links)
        if self.upload:
            u = self.upload
            out.append(by_id.get(u.paper_id or "") or u.title or u.name)
        return out


# ---------------------------------------------------------------- what may be added


def last_attempt(conn: sqlite3.Connection, run_id: str) -> PapersReadPayload | None:
    row = conn.execute(
        "SELECT payload_json FROM events WHERE run_id=? AND type=? ORDER BY id DESC LIMIT 1",
        (run_id, EventType.PAPERS_READ.value),
    ).fetchone()
    return PapersReadPayload.model_validate(json.loads(row[0])) if row else None


def refusal(conn: sqlite3.Connection, run: Run, growth: Growth) -> str | None:
    """Why this cannot be added, or None. Checked before anything changes or costs money."""
    papers = {p.paper.id: p.paper for p in shelf_store.list_papers(conn, run.id)}
    named = [*growth.paper_ids, *([growth.upload.paper_id] if _named(growth) else [])]
    for pid in named:
        paper = papers.get(pid or "")
        if paper is None:
            return "This review does not know one of the papers"
        if paper.retraction is Retraction.RETRACTED:
            return f"'{paper.title}' was retracted, so it cannot be used as evidence"
        if paper.retraction is Retraction.CONCERN:
            return f"'{paper.title}' is under an expression of concern"
        if paper.read_depth is ReadDepth.FULL_TEXT:
            return f"'{paper.title}' has already been read in full"
        if pid in growth.paper_ids and paper.read_depth is ReadDepth.ABSTRACT_ONLY:
            return f"Only the abstract of '{paper.title}' is open; add its PDF instead"
    if _named(growth) and growth.upload:
        paper = papers[growth.upload.paper_id or ""]
        if not is_this_paper(paper.title, growth.upload.text):
            return f"This file does not look like '{paper.title}'"
    if not (growth.paper_ids or growth.links or growth.upload):
        last = last_attempt(conn, run.id)
        if last is None or last.failure is None:
            return "Choose a paper, a link or a file to add"
    return None


def _named(growth: Growth) -> bool:
    return growth.upload is not None and growth.upload.paper_id is not None


# ---------------------------------------------------------------- finding the paper


def title_at_top(title: str, text: str) -> bool:
    """The words of the title stand together near the start. Titles of three words or fewer say
    too little to recognise a paper by."""
    want = title_words(title)
    return len(want) >= 4 and "".join(want) in "".join(title_words(text[:4000]))


def _identifier(text: str) -> str | None:
    """The first DOI or arXiv number on the opening pages, as a link."""
    head = text[:5000]
    if m := re.search(r"arxiv\s*:\s*(\d{4}\.\d{4,5})", head, re.I):
        return f"https://arxiv.org/abs/{clean_arxiv(m[1])}"
    if m := re.search(r"10\.\d{4,9}/[^\s?#\"<>]{3,120}", head):
        found = identifier_in(m[0].rstrip(".,;:)]}"))
        if found:
            kind, value = found
            return f"https://{'arxiv.org/abs' if kind == 'arxiv' else 'doi.org'}/{value}"
    return None


def _guess_title(upload: Upload) -> str:
    for line in upload.text.split("\n")[:12]:
        words = line.split()
        if 4 <= len(words) <= 40 and not re.search(r"@|https?:|doi\b|©", line, re.I):
            return " ".join(words)[:300]
    return re.sub(r"[_-]+", " ", re.sub(r"\.pdf$", "", upload.name, flags=re.I)).strip() or "File"


async def _paper_of_upload(gateway: ToolGateway, shelf: Shelf, up: Upload, round: int):
    """The paper the file is: the one it was added to, one the review knows by its title, one an
    index knows by the identifier printed in it, or a new one."""
    if up.paper_id:
        return next(sp for sp in shelf.items if sp.paper.id == up.paper_id)
    known = [sp for sp in shelf.items if title_at_top(sp.paper.title, up.text)]
    if known:
        return max(known, key=lambda sp: len(sp.paper.title))
    if link := _identifier(up.text):
        record = await record_for_link(gateway, link)
        # The first identifier on the page can be another paper's: the title has to agree.
        if record and title_at_top(record.title, up.text):
            shelf.add(record, found_by=FoundBy.READER, round=round, slot_id=None)
            return shelf.at(record)
    record = PaperRecord(provider="reader", title=up.title or _guess_title(up), url="")
    shelf.add(record, found_by=FoundBy.READER, round=round, slot_id=None)
    return shelf.at(record)


def fitting_slots(
    sp: StoredPaper, slots: list[EvidenceSlot], propositions: dict[str, str], extra: str = ""
) -> list[str]:
    """The points a paper is most likely about, by shared words; every point stays possible."""
    have = _words(f"{sp.paper.title} {sp.abstract} {extra[:4000]}")

    def shared(s: EvidenceSlot) -> int:
        return len(have & _words(f"{s.name} {s.description} {propositions.get(s.id, '')}"))

    return [s.id for s in sorted(slots, key=lambda s: (-shared(s), not s.critical))]


# ---------------------------------------------------------------- the work


class _Work:
    def __init__(self, conn, em, settings: Settings, run: Run, gateway: ToolGateway) -> None:
        self.conn, self.em, self.settings = conn, em, settings
        self.run, self.gateway = run, gateway
        self.round = latest_round(conn, run.id) + 1
        self.shelf = Shelf(conn, run.id)
        self.results: dict[str, AddedPaper] = {}
        self.first: dict[str, int] = {}  # source id -> index of its first new passage

    def note(self, key: str, title: str, why: str, paper_id: str | None = None) -> None:
        self.results[key] = AddedPaper(paper_id=paper_id, title=title, note=why)

    def refuse(self, paper: Paper) -> bool:
        if paper.retraction not in UNUSABLE:
            return False
        why = paper.retraction_note or ""
        word = "Retracted" if paper.retraction is Retraction.RETRACTED else "Under concern"
        self.note(paper.id, paper.title, f"{word}, so it is not used as evidence. {why}".strip(),
                  paper.id)  # fmt: skip
        return True

    def open(self, sp: StoredPaper) -> str | None:
        """The source row of the paper, made or used again. None when it is already there under
        another record."""
        p = sp.paper
        if p.source_id:
            return p.source_id
        url = p.url or f"upload:{p.id}"
        if repo.source_exists(self.conn, self.run.id, canonicalize_url(url) if p.url else url):
            self.note(p.id, p.title, "This page is already part of the review.", p.id)
            return None
        source = repo.insert_source(
            self.conn,
            self.run.id,
            url=url,
            canonical_url=canonicalize_url(url) if p.url else url,
            domain=(urlsplit(url).hostname or "your file").removeprefix("www."),
            publisher=p.venue,
            source_type="scholarly",
            authority_tier=1 if p.version.value == "published" else 2,
            task_id=None,
        )
        self.shelf.update(sp, source_id=source.id)
        self.em.emit(EventType.SOURCE_FOUND, SourceFoundPayload(source=source), round=self.round)
        return source.id

    async def collect(self, growth: Growth) -> list[StoredPaper]:
        """The named and linked papers, looked up, checked for a retraction and opened."""
        wanted = [sp for sp in self.shelf.items if sp.paper.id in growth.paper_ids]
        for link in growth.links:
            record = await record_for_link(self.gateway, link, or_page=True)
            assert record is not None
            new = self.shelf.add(
                record, found_by=FoundBy.READER, round=self.round, slot_id=None
            )  # fmt: skip
            sp = self.shelf.at(record)
            assert sp is not None
            if link not in sp.routes:
                sp.routes.append(link)
            if not new and sp.paper.read_depth is not ReadDepth.NOT_READ:
                self.note(sp.paper.id, sp.paper.title, "Already read by this review.", sp.paper.id)
            elif sp not in wanted:
                wanted.append(sp)
        await asyncio.gather(*(_check(self.gateway, self.shelf, sp) for sp in wanted))
        out = []
        for sp in wanted:
            if self.refuse(sp.paper):
                if sp.paper.retraction is Retraction.RETRACTED:
                    self.shelf.update(
                        sp, screening=Screening.EXCLUDED, screening_reason=RETRACTED
                    )  # fmt: skip
            elif sid := self.open(sp):
                self.include(sp)
                repo.update_source(self.conn, sid, status=SourceStatus.FOUND.value)
                out.append(sp)
        return out

    def include(self, sp: StoredPaper, text: str = "") -> None:
        protocol = shelf_store.get_protocol(self.conn, self.run.id)
        slots = repo.list_slots(self.conn, self.run.id)
        best = fitting_slots(sp, slots, protocol.propositions if protocol else {}, text)
        self.shelf.update(
            sp,
            screening=Screening.INCLUDED,
            screening_reason="Added by the reader",
            slot_ids=list(dict.fromkeys([*sp.paper.slot_ids, *best])),
        )

    async def add_file(self, up: Upload) -> None:
        sp = await _paper_of_upload(self.gateway, self.shelf, up, self.round)
        assert sp is not None
        if sp.paper.read_depth is ReadDepth.FULL_TEXT:
            self.note(sp.paper.id, sp.paper.title, "Already read in full.", sp.paper.id)
            return
        await _check(self.gateway, self.shelf, sp)
        if self.refuse(sp.paper) or not (sid := self.open(sp)):
            return
        source = repo.get_source(self.conn, sid)
        assert source is not None
        stored = {p.text for p in repo.list_passages(self.conn, sid)}
        if {t for t, _, _ in passages_of(up.blocks, self.settings.thresholds)[1]} <= stored:
            self.note(sp.paper.id, sp.paper.title, "This text was already read.", sp.paper.id)
            return
        self.include(sp, up.text)
        self.first[sid] = store_text(
            self.conn, self.em, self.settings, self.run.id, source, up.blocks, round=self.round
        )
        body = {"methods", "results", "discussion", "conclusion"} & {k for k, _ in up.blocks}
        whole = body or len(up.text.split()) >= FULL_TEXT_WORDS
        depth = ReadDepth.FULL_TEXT if whole else ReadDepth.ABSTRACT_ONLY
        # The card is filled again from the whole text; without one the paper counts as unread.
        self.shelf.update(sp, read_depth=depth, text_from="your file", card=None)

    def halt(self) -> None:
        if self.gateway.stop_requested.is_set():
            raise GatewayError(
                FailureType.BLOCKED, "it was stopped before the new version was written"
            )

    def unfinished(self) -> list[str]:
        """Papers whose text was stored but never read, because the model failed at the time."""
        return [
            sid
            for sid, sp in shelf_store.by_source(self.conn, self.run.id).items()
            if sp.paper.card is None
            and sp.paper.read_depth is not ReadDepth.NOT_READ
            and sp.paper.retraction not in UNUSABLE
            and repo.list_passages(self.conn, sid)
        ][:MAX_UNFINISHED]

    async def read(self, growth: Growth) -> int:
        """Everything up to verified claims. Returns how many papers were read."""
        papers = await self.collect(growth)
        if growth.upload:
            await self.add_file(growth.upload)
        changed = self.shelf.flush()
        publish(self.conn, self.em, self.run.id, changed, "Papers added by the reader.",
                self.round)  # fmt: skip
        self.halt()
        ids = {sp.paper.source_id or "" for sp in papers}
        common = (self.gateway, self.conn, self.em, self.settings, self.run.id)
        if ids:
            await run_fetch(*common, round=self.round, only=ids)
            run_split(self.conn, self.em, self.settings, self.run.id, round=self.round)
        for sid in [*ids, *self.unfinished()]:
            if repo.list_passages(self.conn, sid):
                self.first.setdefault(sid, 0)
        self.halt()
        trouble: GatewayError | None = None
        if self.first:
            try:
                await run_read(*common, round=self.round, sources=self.first)
            except GatewayError as exc:
                trouble = exc  # papers read before it still count
        done = 0
        now = shelf_store.by_source(self.conn, self.run.id)
        for sid in dict.fromkeys([*ids, *self.first]):
            p, source = now[sid].paper, repo.get_source(self.conn, sid)
            why = ""
            if p.read_depth is ReadDepth.NOT_READ:
                why = f"No open text could be read: {source.fail_reason if source else ''}".strip()
            elif p.card is None:
                why = "Its text was stored, but the model did not finish reading it."
            else:
                done += 1
            self.results[p.id] = AddedPaper(
                paper_id=p.id, title=p.title, read_depth=p.read_depth, note=why
            )
        if trouble and not done:
            raise trouble
        return done

    async def rewrite(self) -> StopDecision:
        """Judge the new claims, score the points again and write the review from all of it."""
        self.halt()
        common = (self.gateway, self.conn, self.em, self.settings, self.run.id)
        failure: BudgetExceeded | None = None
        try:
            await run_verify(*common, round=self.round)
        except BudgetExceeded as exc:
            failure = exc  # what was judged so far can still be written up
        await run_analyze(*common, round=self.round)
        self.halt()
        decision = self.decide()
        self.em.emit(
            EventType.STOP_DECIDED, StopDecidedPayload(decision=decision), round=self.round
        )
        await synthesize_review(
            self.gateway, self.conn, self.em, self.run, decision, self.round, or_fail=True
        )
        if failure:
            raise failure
        return decision

    def decide(self) -> StopDecision:
        cells = stop_cells(self.conn, self.run.id, latest_round(self.conn, self.run.id))
        conflicts = open_conflict_count(self.conn, self.run.id)
        challenges = repo.list_challenges(self.conn, self.run.id)
        reason = self.run.termination_reason or TerminationReason.MAX_ROUNDS
        met = criteria_met(cells, conflicts, challenges)
        if reason is TerminationReason.CRITERIA_MET and not met:
            reason = TerminationReason.MAX_ROUNDS  # no further search follows a growth
        return final_decision(cells, conflicts, challenges, reason)


async def run_growth(
    run_id: str,
    growth: Growth,
    *,
    settings: Settings,
    handle: RunHandle | None = None,
    deps: RunnerDeps | None = None,
) -> None:
    """Read the added papers and write the review again. Ends with `papers.read` and
    `run.completed`, whatever happens."""
    conn = connect(settings.db_path)
    em = Emitter(conn, run_id)
    result = PapersReadPayload()
    run = repo.get_run(conn, run_id)
    work: _Work | None = None
    try:
        assert run is not None
        settings = academic_settings(settings)

        def warn(w: BudgetWarning) -> None:
            em.emit(
                EventType.BUDGET_WARNING,
                BudgetWarningPayload(limit=w.limit, used=w.used, max=w.max),
            )

        # The nine calls `quality_v2` keeps for the report stay reserved here too.
        limited = run.model_copy(update={"budget": GROW_BUDGET})
        gateway = build_gateway(settings, limited, deps, warn)
        if handle is not None:
            gateway.stop_requested = handle.stop_event
            handle.gateway = gateway
        work = _Work(conn, em, settings, run, gateway)
        result.read = await work.read(growth)
        if result.read or not (growth.paper_ids or growth.links or growth.upload):
            decision = await work.rewrite()
            result.report_version = repo.build_report_view(conn, run_id).version  # type: ignore[union-attr]
            repo.set_run_status(
                conn,
                run_id,
                "running",
                termination_reason=decision.termination_reason.value,
                stop_state=decision.state.value,
            )
    except GatewayError as exc:
        result.failure, result.message = exc.failure, exc.message or exc.failure.value
    except asyncio.CancelledError:
        result.failure = FailureType.BLOCKED
        result.message = "stopped because the server was shutting down"
        raise
    except Exception as exc:  # noqa: BLE001 - recorded as a typed failure and logged, never hidden
        log.exception("adding papers to %s crashed", run_id)
        result.failure = FailureType.STEP_FAILED
        result.message = f"unexpected {type(exc).__name__}"
    finally:
        if handle is not None and handle.gateway is not None:
            handle.gateway.finish()
        if work is not None:
            work.shelf.flush()
            result.papers = list(work.results.values())
        close_growth(conn, run_id, result)
        conn.close()


def close_growth(conn: sqlite3.Connection, run_id: str, result: PapersReadPayload) -> None:
    """The review is a finished one again, with what came of the attempt on record."""
    em = Emitter(conn, run_id)
    em.emit(EventType.PAPERS_READ, result)
    run = repo.get_run(conn, run_id)
    assert run is not None
    em.emit(
        EventType.RUN_COMPLETED,
        RunCompletedPayload(stop_state=run.stop_state, termination_reason=run.termination_reason),
    )
    repo.set_run_status(conn, run_id, "completed", ended=True)


def was_finished(conn: sqlite3.Connection, run_id: str) -> bool:
    """A run that ended once and is running again is one that papers were being added to."""
    return any(e.type is EventType.RUN_COMPLETED for e in read_events(conn, run_id))
