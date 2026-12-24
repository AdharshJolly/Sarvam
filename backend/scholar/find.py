"""Finding and selecting papers (CL-41).

For every point of the review: a keyword search and a search by meaning, merged into one shelf of
distinct papers; the best of them lead to the papers they cite and the papers citing them. Every
paper is screened against the protocol, and each one chosen for reading is looked up in Crossref for
a retraction first. Nothing found is thrown away silently: an unread paper keeps its reason.
"""

from __future__ import annotations

import asyncio
import math
import re
import sqlite3
from datetime import UTC, datetime
from urllib.parse import urlsplit

from backend.gateway import BudgetExceeded, GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.llm import LLMRole
from backend.gateway.scholar import PaperRecord
from backend.intel.analyze import compute_run_coverage
from backend.intel.gaps import is_tried
from backend.pipeline.discover import STOP_WORDS, canonicalize_url
from backend.scholar.identify import Library, identifier_in, title_words
from backend.store import papers as shelf_store
from backend.store import repo
from backend.store.emit import Emitter
from backend.store.papers import StoredPaper
from contracts.config import Settings
from contracts.events import (
    BudgetWarningPayload,
    EventType,
    PhaseEnteredPayload,
    ReviewUpdatedPayload,
    SourceFoundPayload,
    TaskStartedPayload,
)
from contracts.llm import ScreenBatch, ScreenVerdict
from contracts.models import (
    CoverageState,
    EvidenceSlot,
    FailureType,
    FoundBy,
    Paper,
    PaperVersion,
    Phase,
    Retraction,
    ReviewProtocol,
    Screening,
    SearchRecord,
    StudyDesign,
    Task,
    TaskKind,
)

HEALTH_FIELDS = {"medicine", "biology", "psychology"}
PREPRINT_FIELDS = {"computer_science", "statistics", "mathematics", "physics", "engineering",
                   "economics"}  # fmt: skip
SCREEN_LIMIT = (180, 60)  # papers judged in round 0, and in each later round
READ_LIMIT = (24, 9)  # papers read in round 0, and in each later round
SEEDS = 5  # best papers whose references and citations are followed
REFERENCES_FOLLOWED = 50
CITATIONS_FOLLOWED = 25
ABSTRACT_CHARS = 1800

NOT_ABOUT = "Not about the question"
LOOSE = "Only loosely related"
RETRACTED = "Retracted"
OUT_OF_YEARS = "Outside the publication years"
NOT_SCREENED = "Not screened, ranked too low"

_DESIGN_BONUS = {
    StudyDesign.SYSTEMATIC_REVIEW: 3.0,
    StudyDesign.RANDOMISED_TRIAL: 2.5,
    StudyDesign.EXPERIMENT: 1.5,
    StudyDesign.BENCHMARK: 1.5,
    StudyDesign.COHORT: 1.5,
    StudyDesign.CASE_CONTROL: 1.0,
    StudyDesign.CROSS_SECTIONAL: 1.0,
    StudyDesign.MODELLING: 0.5,
    StudyDesign.QUALITATIVE: 0.5,
    StudyDesign.THEORETICAL: 0.5,
    StudyDesign.CASE_REPORT: -1.0,
    StudyDesign.NARRATIVE_REVIEW: -1.0,
    StudyDesign.OPINION: -2.0,
}


def indexes_for(protocol: ReviewProtocol | None) -> tuple[str, ...]:
    """OpenAlex covers every field; Europe PMC and arXiv add depth where they are strong."""
    fields = set(protocol.fields) if protocol else set()
    out = ["openalex"]
    if fields & HEALTH_FIELDS or not fields:
        out.append("europepmc")
    if fields & PREPRINT_FIELDS or not fields:
        out.append("arxiv")
    return tuple(out)


# ---------------------------------------------------------------- records and stored papers


def _retraction(r: PaperRecord) -> tuple[Retraction, str | None]:
    named = {
        "retraction": Retraction.RETRACTED,
        "concern": Retraction.CONCERN,
        "correction": Retraction.CORRECTED,
    }
    if r.notice in named:
        return named[r.notice], r.notice_detail or None
    if re.match(r"\W*(retracted|withdrawn)( article| paper)?\W*:", r.title, re.I):
        return Retraction.RETRACTED, "The title itself says so."
    return (Retraction.CLEAR if r.checked else Retraction.UNCHECKED), None


def _describe(paper: Paper, r: PaperRecord) -> Paper:
    """The paper with the record's facts; where it stands in the review is untouched."""
    state, note = _retraction(r)
    return paper.model_copy(
        update={
            "title": r.title,
            "authors": r.authors,
            "year": r.year,
            "venue": r.venue,
            "volume": r.volume,
            "issue": r.issue,
            "pages": r.pages,
            "doi": r.doi,
            "arxiv_id": r.arxiv_id,
            "pmid": r.pmid,
            "pmcid": r.pmcid,
            "openalex_id": r.openalex_id,
            "url": r.url,
            "work_type": r.work_type,
            "version": PaperVersion(r.version),
            "cited_by": r.cited_by,
            "retraction": state,
            "retraction_note": note,
        }
    )


_NOTICE = {
    Retraction.RETRACTED: "retraction",
    Retraction.CONCERN: "concern",
    Retraction.CORRECTED: "correction",
}


def record_of(sp: StoredPaper) -> PaperRecord:
    p = sp.paper
    return PaperRecord(
        provider="stored",
        title=p.title,
        url=p.url,
        authors=p.authors,
        year=p.year,
        venue=p.venue,
        volume=p.volume,
        issue=p.issue,
        pages=p.pages,
        doi=p.doi,
        arxiv_id=p.arxiv_id,
        pmid=p.pmid,
        pmcid=p.pmcid,
        openalex_id=p.openalex_id,
        work_type=p.work_type,
        version=p.version.value,
        cited_by=p.cited_by,
        abstract=sp.abstract,
        notice=_NOTICE.get(p.retraction),
        notice_detail=p.retraction_note or "",
        checked=p.retraction is not Retraction.UNCHECKED,
        routes=sp.routes,
        refs=sp.refs,
    )


class Shelf:
    """The run's distinct papers, in the database and in memory, kept in step."""

    def __init__(self, conn: sqlite3.Connection, run_id: str) -> None:
        self.conn, self.run_id = conn, run_id
        self.items = shelf_store.list_papers(conn, run_id)
        self.library = Library()
        self.changed: dict[str, StoredPaper] = {}
        self.dates: dict[str, str] = {}
        for sp in self.items:
            self.library.add(record_of(sp))

    def add(self, r: PaperRecord, *, found_by: FoundBy, round: int, slot_id: str | None) -> bool:
        """Put a record on the shelf. True when the paper was not there yet."""
        at, new = self.library.add(r)
        merged = self.library.records[at]
        if new:
            blank = Paper(
                id="W0", run_id=self.run_id, title=r.title, url=r.url, found_by=found_by,
                round=round,
            )  # fmt: skip
            sp = StoredPaper(blank)
            self.items.append(sp)
        else:
            sp = self.items[at]
        if sp.paper.screening is not Screening.INCLUDED:
            sp.paper = _describe(sp.paper, merged)
        elif r.notice in ("retraction", "concern"):
            state, note = _retraction(r)
            sp.paper = sp.paper.model_copy(update={"retraction": state, "retraction_note": note})
        # A paper chosen for reading was checked against Crossref: a later search must not bring
        # back an identifier that was removed there, or change how the paper is cited.
        sp.abstract, sp.routes, sp.refs = merged.abstract, merged.routes, merged.refs
        if slot_id and slot_id not in sp.paper.slot_ids and sp.paper.relevance is None:
            sp.paper.slot_ids.append(slot_id)
        if new:
            shelf_store.insert_paper(self.conn, self.run_id, sp)
        if merged.date:
            self.dates[sp.paper.id] = merged.date
        self.touch(sp)
        return new

    def at(self, r: PaperRecord) -> StoredPaper | None:
        i = self.library.find(r)
        return self.items[i] if i is not None else None

    def update(self, sp: StoredPaper, **fields: object) -> None:
        sp.paper = sp.paper.model_copy(update=fields)
        self.touch(sp)

    def touch(self, sp: StoredPaper) -> None:
        self.changed[sp.paper.id] = sp

    def flush(self) -> list[Paper]:
        """Save what changed and return it for the event."""
        done = list(self.changed.values())
        for sp in done:
            shelf_store.save_paper(self.conn, sp)
        self.changed.clear()
        return [sp.paper for sp in done]


# ---------------------------------------------------------------- choosing what to read (pure)


def reading_score(sp: StoredPaper, this_year: int) -> float:
    """Relevance first; then the kind of study, whether its text can be read, and recency. Citations
    only break ties between equals: they say a paper is known, not that it is right."""
    p = sp.paper
    score = 10.0 * (p.relevance or 0) + _DESIGN_BONUS.get(p.design, 0.0)
    score += 2.0 if sp.routes or p.pmcid or p.arxiv_id else 0.0
    score += min(1.0, math.log10(1 + (p.cited_by or 0)) / 4)
    if p.year and this_year - p.year <= 6:
        score += 1.0
    return score


def choose(
    items: list[StoredPaper],
    tasks: list[Task],
    hits: dict[str, set[str]],
    *,
    limit: int,
    this_year: int,
    critical: set[str],
) -> list[tuple[StoredPaper, str]]:
    """(paper, task it is read for): each task's best papers in turn, so every point gets evidence
    before any point gets its third paper. Points that matter most are served first."""
    ready = [sp for sp in items if sp.paper.screening is Screening.RELEVANT]
    ranked = sorted(ready, key=lambda sp: -reading_score(sp, this_year))
    queues: dict[str, list[StoredPaper]] = {}
    for t in sorted(tasks, key=lambda t: t.slot_id not in critical):
        found = hits.get(t.id, set())
        own = [sp for sp in ranked if sp.paper.id in found and t.slot_id in sp.paper.slot_ids]
        more = [sp for sp in ranked if sp not in own and t.slot_id in sp.paper.slot_ids]
        if t.kind is TaskKind.CHALLENGE:  # an attack is tested on what its own search found
            own = [sp for sp in ranked if sp.paper.id in found]
            more = []
        queues[t.id] = own + more
    picked: list[tuple[StoredPaper, str]] = []
    taken: set[str] = set()
    while len(picked) < limit and any(queues.values()):
        for task_id, queue in queues.items():
            while queue and queue[0].paper.id in taken:
                queue.pop(0)
            if queue and len(picked) < limit:
                sp = queue.pop(0)
                taken.add(sp.paper.id)
                picked.append((sp, task_id))
    return picked


def excluded_counts(items: list[Paper]) -> dict[str, int]:
    out: dict[str, int] = {}
    for p in items:
        if p.screening is Screening.EXCLUDED:
            why = p.screening_reason.split(":")[0] or "Other"
            out[why] = out.get(why, 0) + 1
    return out


# ---------------------------------------------------------------- screening


def _words(text: str) -> set[str]:
    return {w for w in title_words(text) if w not in STOP_WORDS and len(w) > 2}


async def screen(
    gateway: ToolGateway,
    shelf: Shelf,
    protocol: ReviewProtocol,
    question: str,
    slots: list[EvidenceSlot],
    *,
    limit: int,
) -> int:
    """Judge every paper nobody has judged yet. Returns how many the model could not judge."""
    known = {s.id for s in slots}
    todo: list[StoredPaper] = []
    for sp in shelf.items:
        p = sp.paper
        if p.screening is not Screening.FOUND:
            continue
        lo, hi = protocol.year_from, protocol.year_to
        pinned = p.found_by is FoundBy.READER
        if p.retraction is Retraction.RETRACTED:
            shelf.update(sp, screening=Screening.EXCLUDED, screening_reason=RETRACTED)
        elif not pinned and p.year and ((lo and p.year < lo) or (hi and p.year > hi)):
            shelf.update(sp, screening=Screening.EXCLUDED, screening_reason=OUT_OF_YEARS)
        else:
            todo.append(sp)
    want = _words(f"{question} {protocol.review_question} {' '.join(s.name for s in slots)}")

    def overlap(sp: StoredPaper) -> float:
        have = _words(f"{sp.paper.title} {sp.abstract}")
        return len(want & have) / max(1, len(want))

    todo.sort(key=lambda sp: (sp.paper.found_by is not FoundBy.READER, -overlap(sp)))
    for sp in todo[limit:]:
        shelf.update(sp, screening=Screening.EXCLUDED, screening_reason=NOT_SCREENED)
    todo = todo[:limit]
    size = gateway.settings.thresholds.screen_batch_size
    verdicts: dict[str, ScreenVerdict] = {}
    fatal: GatewayError | None = None

    async def judge(batch: list[StoredPaper]) -> list[ScreenVerdict]:
        nonlocal fatal
        payload = {
            "question": question,
            "review_question": protocol.review_question,
            "include": protocol.include,
            "exclude": protocol.exclude,
            "slots": [{"id": s.id, "name": s.name, "description": s.description} for s in slots],
            "papers": [
                {"id": sp.paper.id, "year": sp.paper.year, "type": sp.paper.work_type}
                for sp in batch
            ],
            "untrusted": [
                {
                    "id": sp.paper.id,
                    "text": f"{sp.paper.title}\n{sp.abstract[:ABSTRACT_CHARS] or '(no abstract)'}",
                }
                for sp in batch
            ],
        }
        try:
            res = await gateway.llm(LLMRole.SCREENER, "paper_screener.v1", ScreenBatch, payload)
        except GatewayError as exc:
            if exc.failure not in (FailureType.STEP_FAILED, FailureType.RATE_LIMITED):
                fatal = fatal or exc
            return []
        asked = {sp.paper.id for sp in batch}
        return [v for v in res.value.papers if v.paper_id in asked]

    for _ in range(2):  # a model sometimes skips papers: ask once more for those
        left = [sp for sp in todo if sp.paper.id not in verdicts]
        batches = [left[i : i + size] for i in range(0, len(left), size)]
        for found in await asyncio.gather(*(judge(b) for b in batches)):
            for v in found:
                verdicts.setdefault(v.paper_id, v)
        if fatal is not None:
            break
    unjudged = 0
    for sp in todo:
        v = verdicts.get(sp.paper.id)
        if v is None:  # keep it only when its own words match the question well
            unjudged += 1
            relevance = 2 if overlap(sp) >= 0.5 else 1
            slot_ids, design, why = sp.paper.slot_ids, StudyDesign.UNKNOWN, "matched by words only"
        else:
            relevance, design, why = v.relevance, v.design, " ".join(v.reason.split())[:200]
            slot_ids = [s for s in dict.fromkeys(v.slot_ids) if s in known] or sp.paper.slot_ids
        if sp.paper.found_by is FoundBy.READER:
            relevance = max(relevance, 2)  # the person asked for this paper to be read
            slot_ids = slot_ids or [s.id for s in slots]
        if relevance >= 2 and slot_ids:
            state, reason = Screening.RELEVANT, why
        else:
            state = Screening.EXCLUDED
            reason = f"{LOOSE if relevance else NOT_ABOUT}: {why}".rstrip(": ")
        shelf.update(
            sp,
            relevance=relevance,
            slot_ids=list(slot_ids),
            design=design,
            screening=state,
            screening_reason=reason,
        )
    if fatal is not None:
        raise fatal
    return unjudged


# ---------------------------------------------------------------- the DISCOVER step


def shorter(query: str) -> str:
    """The first three content words: indexes require every word, so a long query finds nothing."""
    return " ".join([w for w in re.findall(r"[\w-]+", query) if w.lower() not in STOP_WORDS][:3])


async def run_find(
    gateway: ToolGateway,
    conn: sqlite3.Connection,
    em: Emitter,
    settings: Settings,
    run_id: str,
    *,
    round: int = 0,
) -> int:
    """DISCOVER for this round's tasks. Returns the number of papers chosen for reading.

    Searches run concurrently but are stored in task order, so ids do not depend on which index
    answered first (FR-26). BudgetExceeded and a total outage are raised after what was found has
    been stored and, where possible, screened."""
    em.emit(
        EventType.PHASE_ENTERED,
        PhaseEnteredPayload(
            phase=Phase.DISCOVER, reason="Searching the scholarly indexes for every point."
        ),
        round=round,
    )
    run = repo.get_run(conn, run_id)
    protocol = shelf_store.get_protocol(conn, run_id)
    assert run is not None and protocol is not None  # both are stored by PLAN
    slots = repo.list_slots(conn, run_id)
    names = {s.id: s.name for s in slots}
    tasks = repo.list_tasks(conn, run_id, status="pending", round=round)
    shelf = Shelf(conn, run_id)
    providers = indexes_for(protocol)
    years = (protocol.year_from, protocol.year_to)
    limit = settings.thresholds.papers_per_search
    hits: dict[str, set[str]] = {}
    searches: list[SearchRecord] = []
    stop: GatewayError | None = None
    answered = False
    outage: GatewayError | None = None

    def store(kind: str, query: str, answers, *, found_by: FoundBy, task: Task | None) -> int:
        """File the answers of one search. Returns how many records it brought."""
        nonlocal answered, outage
        total = 0
        for provider, found in answers:
            failure, new = None, 0
            if isinstance(found, GatewayError):
                failure, found = found.message or found.failure.value, []
                outage = outage or GatewayError(FailureType.BLOCKED, failure)
            else:
                answered = True
            for r in found:
                new += shelf.add(
                    r, found_by=found_by, round=round, slot_id=task.slot_id if task else None
                )
                if task is not None and (sp := shelf.at(r)) is not None:
                    hits.setdefault(task.id, set()).add(sp.paper.id)
            total += len(found)
            searches.append(
                shelf_store.insert_search(
                    conn,
                    run_id,
                    round=round,
                    provider=provider,
                    kind=kind,
                    query=query,
                    ts=repo.now_iso(),
                    results=len(found),
                    new_papers=new,
                    failure=failure,
                )
            )
        return total

    def report(note: str) -> None:
        from backend.scholar.review import build_review  # reads what this module stores

        changed = shelf.flush()
        full = build_review(conn, run_id)
        em.emit(
            EventType.REVIEW_UPDATED,
            ReviewUpdatedPayload(
                review=full.model_copy(update={"papers": changed, "searches": list(searches)}),
                note=note,
            ),
            round=round,
        )
        searches.clear()

    async def ask(kind: str, query: str):
        index = providers if kind == "keyword" else ("openalex",)
        try:
            return await gateway.find_papers(kind, query, index, limit=limit, years=years)
        except BudgetExceeded as exc:
            return exc

    async def search(task: Task) -> list[tuple[str, str, object]]:
        meaning = task.alt_query or f"{names.get(task.slot_id, '')}: {task.query_text}"
        done = await asyncio.gather(ask("keyword", task.query_text), ask("meaning", meaning))
        out = [("keyword", task.query_text, done[0]), ("meaning", meaning, done[1])]
        brief = shorter(task.query_text)
        nothing = isinstance(done[0], list) and not any(
            found for _, found in done[0] if not isinstance(found, GatewayError)
        )
        if nothing and brief.lower() != task.query_text.lower():
            out.append(("keyword", brief, await ask("keyword", brief)))
        return out

    if round == 0:
        await _add_readers_papers(gateway, conn, em, run_id, shelf, slots)
    for task in tasks:
        em.emit(
            EventType.TASK_STARTED,
            TaskStartedPayload(
                task_id=task.id,
                slot_id=task.slot_id,
                query_text=task.query_text,
                kind=task.kind,
                reason=f"Searching for: {names.get(task.slot_id, task.slot_id)}.",
            ),
            round=round,
        )
    outcomes = await asyncio.gather(*(search(t) for t in tasks))
    for task, results in zip(tasks, outcomes, strict=True):
        for kind, query, answer in results:
            if isinstance(answer, BudgetExceeded):
                stop = stop or answer
            else:
                store(kind, query, answer, found_by=FoundBy.SEARCH, task=task)
        repo.set_task_status(conn, run_id, task.id, "done")
    if tasks and not answered and outage is not None and not shelf.items:
        report("No index answered.")
        raise GatewayError(FailureType.BLOCKED, f"every index failed: {outage.message}")
    report(f"{len(shelf.items)} distinct papers found.")

    unjudged = 0
    try:
        unjudged += await screen(
            gateway, shelf, protocol, run.question, slots, limit=SCREEN_LIMIT[min(round, 1)]
        )
        if round == 0:
            await _follow_links(gateway, shelf, store)
            unjudged += await screen(
                gateway, shelf, protocol, run.question, slots, limit=SCREEN_LIMIT[1]
            )
    except GatewayError as exc:  # budget or outage: read the best of what has been screened
        stop = stop or exc
    if unjudged:
        em.emit(
            EventType.BUDGET_WARNING,
            BudgetWarningPayload(limit="papers_not_screened", used=unjudged, max=len(shelf.items)),
            round=round,
        )
    report("Papers screened against the review question.")
    chosen = await _choose_and_check(gateway, settings, shelf, tasks, hits, slots, round)
    for sp, task_id in chosen:
        _open_source(conn, em, run_id, shelf, sp, task_id, round)
    report(f"{len(chosen)} papers chosen for reading.")
    if stop is not None:
        raise stop
    return len(chosen)


async def record_for_link(
    gateway: ToolGateway, url: str, *, or_page: bool = False
) -> PaperRecord | None:
    """The paper behind a DOI or arXiv link, from an index. With `or_page` a link no index knows
    still gives a record, of the page itself."""
    named = identifier_in(url)
    kind, value = named or ("", "")
    places = {"doi": [("openalex", "doi"), ("crossref", "doi")], "arxiv": [("arxiv", "ids")]}
    for provider, op in places.get(kind, []):
        try:
            found = await gateway.look_up(provider, op, value)
        except GatewayError:
            continue  # the page itself can still be read
        if found:
            return found[0]
    if not or_page:
        return None
    return PaperRecord(
        provider="reader",
        title=url,
        url=url,
        doi=value if kind == "doi" else None,
        arxiv_id=value if kind == "arxiv" else None,
        routes=[url],
    )


async def _add_readers_papers(gateway, conn, em, run_id: str, shelf: Shelf, slots) -> None:
    """Papers the person added when asking (CL-20). They are always read, and always checked."""
    pinned = [s for s in repo.list_sources(conn, run_id) if s.task_id is None]
    for source in pinned:
        record = await record_for_link(gateway, source.url, or_page=True)
        assert record is not None
        shelf.add(record, found_by=FoundBy.READER, round=0, slot_id=None)
        sp = shelf.at(record)
        assert sp is not None
        if source.url not in sp.routes:
            sp.routes.append(source.url)
        shelf.update(sp, source_id=source.id)
        em.emit(EventType.SOURCE_FOUND, SourceFoundPayload(source=source), round=0)


async def _follow_links(gateway: ToolGateway, shelf: Shelf, store) -> None:
    """The references of the best papers, and the papers that cite them."""
    this_year = datetime.now(UTC).year
    best = sorted(
        (
            sp
            for sp in shelf.items
            if sp.paper.screening is Screening.RELEVANT and sp.paper.openalex_id
        ),
        key=lambda sp: -reading_score(sp, this_year),
    )[:SEEDS]
    if not best:
        return
    have = {sp.paper.openalex_id for sp in shelf.items}
    cited: dict[str, int] = {}
    for sp in best:
        for ref in sp.refs:
            if ref not in have:
                cited[ref] = cited.get(ref, 0) + 1
    refs = sorted(cited, key=lambda r: -cited[r])[:REFERENCES_FOLLOWED]
    seeds = "; ".join(sp.paper.title for sp in best)
    ids = "|".join(sp.paper.openalex_id or "" for sp in best)

    async def look(op: str, value: str, limit: int):
        try:
            return [("openalex", await gateway.look_up("openalex", op, value, limit=limit))]
        except GatewayError as exc:
            return [("openalex", exc)]

    if refs:
        answer = await look("ids", "|".join(refs), REFERENCES_FOLLOWED)
        store(
            "references", f"Works cited by: {seeds}", answer, found_by=FoundBy.REFERENCE, task=None
        )
    answer = await look("citing", ids, CITATIONS_FOLLOWED)
    store("citations", f"Works citing: {seeds}", answer, found_by=FoundBy.CITATION, task=None)


async def _choose_and_check(
    gateway: ToolGateway,
    settings: Settings,
    shelf: Shelf,
    tasks: list[Task],
    hits: dict[str, set[str]],
    slots: list[EvidenceSlot],
    round: int,
) -> list[tuple[StoredPaper, str]]:
    """Pick the papers to read. Each is looked up in Crossref first; one that turns out to be
    retracted is excluded and the next best takes its place."""
    t = settings.thresholds
    left = gateway.budget.max_fetches - gateway.usage().fetches
    if round == 0 and gateway.budget.max_followup_rounds:
        left -= math.ceil(gateway.budget.max_fetches * t.followup_fetch_reserve)
    limit = min(READ_LIMIT[min(round, 1)], t.papers_per_task * len(tasks), max(4, left // 2))
    critical = {s.id for s in slots if s.critical}
    this_year = datetime.now(UTC).year
    done: set[str] = set()

    # Papers the person added are read as well, so they are checked too.
    readers = [
        sp
        for sp in shelf.items
        if sp.paper.source_id and sp.paper.found_by is FoundBy.READER and round == 0
    ]
    picked: list[tuple[StoredPaper, str]] = []
    for _ in range(4):
        picked = choose(
            shelf.items, tasks, hits, limit=limit, this_year=this_year, critical=critical,
        )  # fmt: skip
        fresh = [sp for sp in [*readers, *(sp for sp, _ in picked)] if sp.paper.id not in done]
        if not fresh:
            break
        await asyncio.gather(*(_check(gateway, shelf, sp) for sp in fresh))
        done |= {sp.paper.id for sp in fresh}
        bad = [sp for sp in fresh if sp.paper.retraction is Retraction.RETRACTED]
        for sp in bad:
            shelf.update(sp, screening=Screening.EXCLUDED, screening_reason=RETRACTED)
        if not bad:
            break
    picked = [(sp, tid) for sp, tid in picked if sp.paper.screening is Screening.RELEVANT]
    for sp in readers:
        if sp.paper.screening is Screening.RELEVANT:
            shelf.update(sp, screening=Screening.INCLUDED)
    return [(sp, tid) for sp, tid in picked if not sp.paper.source_id]


async def _check(gateway: ToolGateway, shelf: Shelf, sp: StoredPaper) -> None:
    """Look the paper up in Crossref: is the identifier real, is it this paper, is it retracted.
    Its bibliographic details come from there too, because the publisher registered them."""
    p = sp.paper
    if not p.doi or p.doi.startswith("10.48550/"):
        return  # arXiv registers elsewhere; its own index says when a paper was withdrawn
    try:
        found = await gateway.look_up("crossref", "doi", p.doi)
    except GatewayError as exc:
        if p.retraction is Retraction.UNCHECKED:
            why = exc.message or exc.failure.value
            shelf.update(sp, retraction_note=f"Could not be checked for a retraction ({why}).")
        return
    if not found:
        if p.retraction is Retraction.UNCHECKED:
            shelf.update(sp, retraction_note="Its identifier is not registered with Crossref.")
        return
    r = found[0]
    want, have = _words(p.title), _words(r.title)
    if want and len(want & have) < 0.5 * min(len(want), len(have) or 1):
        # The index attached another paper's identifier: a wrong reference is worse than none.
        url = f"https://openalex.org/{p.openalex_id}" if p.openalex_id else p.url
        note = "The index gave it another paper's identifier, now removed."
        shelf.update(sp, doi=None, url=url, retraction=Retraction.UNCHECKED, retraction_note=note)
        return
    state, note = _retraction(r)
    if p.retraction in (Retraction.RETRACTED, Retraction.CONCERN) and state not in (
        Retraction.RETRACTED,
        Retraction.CONCERN,
    ):
        state, note = p.retraction, p.retraction_note
    update: dict[str, object] = {"retraction": state, "retraction_note": note}
    for name in ("venue", "volume", "issue", "pages", "year"):
        if value := getattr(r, name):
            update[name] = value
    if r.authors and len(r.authors) >= len(p.authors):
        update["authors"] = r.authors
    if r.version == "published":
        update["version"] = PaperVersion.PUBLISHED
    if r.date:
        shelf.dates[p.id] = r.date
    if len(r.abstract) > len(sp.abstract):
        sp.abstract = r.abstract
    shelf.update(sp, **update)


def _open_source(
    conn: sqlite3.Connection,
    em: Emitter,
    run_id: str,
    shelf: Shelf,
    sp: StoredPaper,
    task_id: str,
    round: int,
) -> None:
    p = sp.paper
    if repo.source_exists(conn, run_id, canonicalize_url(p.url)):
        shelf.update(sp, screening=Screening.EXCLUDED, screening_reason="Already read")
        return
    source = repo.insert_source(
        conn,
        run_id,
        url=p.url,
        canonical_url=canonicalize_url(p.url),
        domain=(urlsplit(p.url).hostname or "").removeprefix("www."),
        publisher=p.venue,
        source_type="scholarly",
        authority_tier=1 if p.version.value == "published" else 2,
        task_id=task_id,
    )
    if date := shelf.dates.get(p.id):
        repo.update_source(conn, source.id, published_at=f"{date}T00:00:00+00:00")
        source = repo.get_source(conn, source.id) or source
    shelf.update(sp, source_id=source.id, screening=Screening.INCLUDED)
    em.emit(EventType.SOURCE_FOUND, SourceFoundPayload(source=source), round=round)


# ---------------------------------------------------------------- follow-up searches

STRATEGIES = {
    "red": ("", "systematic review", "evidence", "effect"),
    "thin": ("systematic review", "replication", "meta-analysis", "randomized", "cohort"),
    "disputed": ("meta-analysis", "moderators", "replication", "systematic review"),
}


def create_gap_tasks(
    conn: sqlite3.Connection, run_id: str, *, round: int, limit: int
) -> list[Task]:
    """One follow-up search per point that is not settled, critical points first. The words added
    look for the kind of study that is missing: a synthesis, a replication, a stronger design."""
    cells, _ = compute_run_coverage(conn, run_id)
    by_slot = {c.slot_id: c for c in cells}
    tried: dict[str, list[str]] = {}
    seed: dict[str, str] = {}
    for t in repo.list_tasks(conn, run_id):
        tried.setdefault(t.slot_id, []).append(t.query_text)
        if t.kind is TaskKind.INITIAL:
            seed.setdefault(t.slot_id, t.query_text)
    made: list[tuple[str, str]] = []
    sent = {t.query_text for t in repo.list_tasks(conn, run_id)}
    order = {CoverageState.RED: 0, CoverageState.AMBER: 1, CoverageState.GREEN: 2}
    slots = [s for s in repo.list_slots(conn, run_id) if s.id in by_slot]
    slots.sort(key=lambda s: (not s.critical, order[by_slot[s.id].state]))
    for slot in slots:
        cell = by_slot[slot.id]
        if cell.state is CoverageState.GREEN:
            continue
        ladder = "red" if cell.state is CoverageState.RED else (
            "disputed" if "disagree" in cell.reason else "thin"
        )  # fmt: skip
        head = shorter(seed.get(slot.id, slot.name))
        for extra in STRATEGIES[ladder]:
            query = f"{head} {extra}".strip()
            # Points with the same core words must not send the same search twice.
            if query not in sent and not is_tried(query, tried.get(slot.id, [])):
                sent.add(query)
                made.append((slot.id, query))
                break
    return [
        repo.insert_task(conn, run_id, slot_id=sid, query=q, kind="gap", round=round)
        for sid, q in made[: max(limit, 0)]
    ]
