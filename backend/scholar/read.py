"""Reading the chosen papers (CL-41): fetch the best open text, cut it at its headings, then one
reading per paper that fills a study card and extracts claims. Every value on the card and every
claim must quote the paper; code checks the quote, the numbers and the study design.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sqlite3
from contextlib import nullcontext
from pathlib import Path

from backend.gateway import BudgetExceeded, CallMetrics, GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.fetch import FetchResult
from backend.gateway.llm import LLMRole
from backend.gateway.scholar import archive_xml, full_text_xml
from backend.pipeline.claims import quote_in_passage, validate_draft
from backend.pipeline.dates import lost_hedge
from backend.pipeline.discover import canonicalize_url
from backend.pipeline.extract import clean_html, rank_passages
from backend.pipeline.pdftext import UnreadablePdf, clean_pdf_isolated
from backend.scholar.review import build_review
from backend.scholar.text import (
    Block,
    cap,
    from_jats,
    from_plain,
    is_full_text,
    is_this_paper,
    passages_of,
)
from backend.store import papers as shelf_store
from backend.store import repo
from backend.store.emit import Emitter
from backend.store.papers import StoredPaper
from backend.synth.report_verify import numbers_in
from contracts.config import Settings, Thresholds
from contracts.events import (
    BudgetWarningPayload,
    ClaimCreatedPayload,
    ClaimRejectedPayload,
    EventType,
    PassagesCreatedPayload,
    PhaseEnteredPayload,
    ReviewUpdatedPayload,
    SourceFailedPayload,
    SourceFetchedPayload,
)
from contracts.llm import CardFieldDraft, PaperReading, StudyCardDraft
from contracts.models import (
    CardField,
    EvidenceSlot,
    FailureType,
    Paper,
    Passage,
    Phase,
    ReadDepth,
    Source,
    SourceStatus,
    StudyCard,
    StudyDesign,
)

PDF_WORKERS = 2
MIN_ABSTRACT_WORDS = 40
MAX_CLAIMS_PER_SLOT = 4
MAX_CLAIMS_PER_PAPER = 12
MAX_PASSAGES = 22  # per reading: about 3,500 words
PER_SLOT_PASSAGES = 4
CARD_FIELDS = tuple(StudyCardDraft.model_fields)
# What every reading includes besides the passages that match the points: the parts a study card
# needs. (section, how many passages of it)
CARD_SECTIONS = (("abstract", 2), ("methods", 3), ("results", 3), ("limitations", 1),
                 ("discussion", 1), ("conclusion", 1), ("funding", 1))  # fmt: skip

_REVIEW = re.compile(
    r"\b(systematic(ally)?\W+(\w+\W+){0,2}(review|search|literature|map)"
    r"|meta-?\s?analy|umbrella review|scoping review)",
    re.I,
)
_RANDOMISED = re.compile(r"\brandomi[sz](ed|ation|ly)\b|\brandom(ly)?\s+(assign|allocat)", re.I)
_NATURAL = re.compile(
    r"natural experiment|quasi-?\s?(natural|experiment)|difference-?\s?in-?\s?differences?"
    r"|interrupted time[- ]series|regression discontinuity",
    re.I,
)
_WAS_RANDOMISED = re.compile(
    r"\b(in|:) an? ((cluster|parallel|crossover)[- ])?randomi[sz]ed (controlled |clinical )?trial\b"
    r"|\bwere (then )?randomi[sz]ed\b|\bwe randomi[sz]ed\b",
    re.I,
)
_CITES = re.compile(
    r"\bet al\b|\(\s*[A-Z][\w'’-]+[^()]{0,60}\b(19|20)\d\d[a-z]?\s*[;,)]"
    r"|\[\d{1,3}([,\u2013-]\s*\d{1,3})*\]"
)
_SAMPLE = re.compile(
    r"\bn\s*=\s*(\d[\d,]*)"
    r"|\b(\d[\d,]*)\s+(?:\w+\s+){0,4}?(?:participants?|patients?|people|persons?|adults?|children"
    r"|students?|pupils?|women|men|subjects?|respondents?|workers?|employees?|individuals?|households?"
    r"|users?|teachers?|adolescents?|infants?|volunteers?)\b",
    re.I,
)


# ---------------------------------------------------------------- ACQUIRE


ARCHIVES = ("Europe PMC full text", "PubMed Central full text")
ARCHIVE_AT_ONCE = 2  # asked for more at a time, Europe PMC stops answering


def routes_for(sp: StoredPaper, limit: int) -> list[tuple[str, str]]:
    """(address, what it is), best first: marked-up text, then PDF files, then web pages."""
    p = sp.paper
    out: list[tuple[str, str]] = []
    if p.pmcid:
        out.append((archive_xml(p.pmcid), "PubMed Central full text"))
        out.append((full_text_xml(p.pmcid), "Europe PMC full text"))
    if p.arxiv_id:
        out.append((f"https://arxiv.org/pdf/{p.arxiv_id}", "arXiv PDF"))

    def is_file(url: str) -> bool:
        return bool(re.search(r"pdf", url, re.I))

    for url in sorted(sp.routes, key=lambda u: not is_file(u)):
        if "arxiv.org/" in url and p.arxiv_id:
            continue
        if re.search(r"ncbi\.nlm\.nih\.gov/pmc|pmc\.ncbi|europepmc\.org/articles", url):
            continue  # pages for people; programs get the same text from the addresses above
        out.append((url, "open-access PDF" if is_file(url) else "open-access page"))
    seen: set[str] = set()
    unique = []
    for url, name in out:
        if (key := canonicalize_url(url)) not in seen:
            seen.add(key)
            unique.append((url, name))
    return unique[:limit]


async def blocks_of(res: FetchResult, char_cap: int, slots: asyncio.Semaphore) -> list[Block]:
    """The sections of a fetched file. [] when it holds no usable text."""
    if res.content_type == "application/pdf":
        async with slots:
            try:
                text, _ = await clean_pdf_isolated(res.body, char_cap)
            except UnreadablePdf:
                return []
        return from_plain(text)
    if res.content_type.endswith("xml") and res.content_type != "application/xhtml+xml":
        title, blocks = await asyncio.to_thread(from_jats, res.body)
        return cap([("abstract", title), *blocks], char_cap) if blocks else []
    text, _ = clean_html(res.text(), char_cap)
    return from_plain(text)


def _folder(settings: Settings, run_id: str) -> Path:
    folder = settings.artifact_dir / run_id
    folder.mkdir(parents=True, exist_ok=True)
    return folder


async def run_fetch(
    gateway: ToolGateway,
    conn: sqlite3.Connection,
    em: Emitter,
    settings: Settings,
    run_id: str,
    *,
    round: int = 0,
    only: set[str] | None = None,
) -> int:
    """ACQUIRE: the full text where it is open, else the abstract. Returns the papers read.
    `only` names the sources of papers added later, which belong to no search task."""
    tasks = {t.id: t.round for t in repo.list_tasks(conn, run_id)}
    sources = [
        s
        for s in repo.list_sources(conn, run_id, status="found")
        if (s.id in only if only is not None else tasks.get(s.task_id or "", 0) == round)
    ]
    em.emit(
        EventType.PHASE_ENTERED,
        PhaseEnteredPayload(
            phase=Phase.ACQUIRE,
            reason=f"Fetching the text of {len(sources)} papers; where it is not open, the "
            "abstract is used and marked as such.",
        ),
        round=round,
    )
    by_source = shelf_store.by_source(conn, run_id)
    pdf_slots = asyncio.Semaphore(PDF_WORKERS)
    archives = asyncio.Semaphore(ARCHIVE_AT_ONCE)
    t = settings.thresholds
    stop: BudgetExceeded | None = None

    async def one(sp: StoredPaper) -> tuple[list[Block], ReadDepth, str, str]:
        """(sections, depth, where from, why no full text)"""
        nonlocal stop
        why = "no open copy was found"
        page: list[Block] = []
        for url, name in routes_for(sp, t.paper_routes):
            try:
                async with archives if name in ARCHIVES else nullcontext():
                    res = (await gateway.fetch(url)).value
            except BudgetExceeded as exc:
                stop = stop or exc
                why = "the page budget was used up"
                break
            except GatewayError as exc:
                why = exc.message or exc.failure.value
                continue
            blocks = await blocks_of(res, t.paper_char_cap, pdf_slots)
            text = "\n".join(b for _, b in blocks)
            own_title = sp.paper.title != sp.paper.url  # a pasted link has no title to compare
            if own_title and not is_this_paper(sp.paper.title, text):
                why = "the open copy is a different document"
                continue
            if is_full_text(blocks):
                return blocks, ReadDepth.FULL_TEXT, name, ""
            why = "the open copy is only a preview"
            page = page or [b for b in blocks if b[0] == "abstract"] or blocks[:1]
        abstract = sp.abstract.strip()
        if len(abstract.split()) >= MIN_ABSTRACT_WORDS:
            return [("abstract", abstract)], ReadDepth.ABSTRACT_ONLY, "abstract in the index", why
        if sum(len(b.split()) for _, b in page) >= 2 * MIN_ABSTRACT_WORDS:
            text = "\n".join(b for _, b in page)
            return [("abstract", text)], ReadDepth.ABSTRACT_ONLY, "abstract on the web page", why
        return [], ReadDepth.NOT_READ, "", why

    work = [(s, by_source[s.id]) for s in sources if s.id in by_source]
    done = await asyncio.gather(*(one(sp) for _, sp in work))
    read = 0
    changed: list[Paper] = []
    for (source, sp), (blocks, depth, where, why) in zip(work, done, strict=True):
        if depth is ReadDepth.NOT_READ:
            repo.update_source(
                conn, source.id, status=SourceStatus.SOURCE_UNAVAILABLE.value, fail_reason=why
            )
            em.emit(
                EventType.SOURCE_FAILED,
                SourceFailedPayload(
                    source_id=source.id, failure=FailureType.SOURCE_UNAVAILABLE, reason=why
                ),
                round=round,
            )
        else:
            text, _, _ = passages_of(blocks, t)
            folder = _folder(settings, run_id)
            (folder / f"{source.id}.txt").write_text(text, encoding="utf-8", newline="\n")
            (folder / f"{source.id}.sections.json").write_text(
                json.dumps(blocks, ensure_ascii=False), encoding="utf-8"
            )
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
            repo.update_source(
                conn,
                source.id,
                status=SourceStatus.FETCHED.value,
                content_hash=digest,
                retrieved_at=repo.now_iso(),
                fail_reason=f"abstract_only: {why}" if why else None,
            )
            em.emit(
                EventType.SOURCE_FETCHED,
                SourceFetchedPayload(source_id=source.id, chars=len(text), content_hash=digest),
                round=round,
            )
            read += 1
        sp.paper = sp.paper.model_copy(update={"read_depth": depth, "text_from": where or None})
        shelf_store.save_paper(conn, sp)
        changed.append(sp.paper)
    full = sum(p.read_depth is ReadDepth.FULL_TEXT for p in changed)
    publish(conn, em, run_id, changed, f"{full} papers read in full, {read - full} as abstracts.",
            round)  # fmt: skip
    if stop is not None:
        raise stop
    return read


def store_text(
    conn: sqlite3.Connection,
    em: Emitter,
    settings: Settings,
    run_id: str,
    source: Source,
    blocks: list[Block],
    *,
    round: int,
) -> int:
    """Store text a person supplied. A paper known only by its abstract keeps those passages, and
    the claims that quote them: the new text is added after them. Returns the index of the first
    new passage."""
    old = repo.list_passages(conn, source.id)
    text, items, sections = passages_of(blocks, settings.thresholds)
    path = _folder(settings, run_id) / f"{source.id}.txt"
    before = ""
    if old:
        before = path.read_text(encoding="utf-8") if path.exists() else ""
        before = before.ljust(max(p.char_end for p in old)) + "\n\n"
    text = before + text
    path.write_text(text, encoding="utf-8", newline="\n")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    repo.update_source(
        conn,
        source.id,
        status=SourceStatus.FETCHED.value,
        content_hash=digest,
        retrieved_at=repo.now_iso(),
        fail_reason=None,
    )
    em.emit(
        EventType.SOURCE_FETCHED,
        SourceFetchedPayload(source_id=source.id, chars=len(text), content_hash=digest),
        round=round,
    )
    first = max((p.idx for p in old), default=-1) + 1
    shift = len(before)
    moved = [(t, a + shift, b + shift) for t, a, b in items]
    repo.insert_passages(conn, source.id, moved, sections, first=first)
    em.emit(
        EventType.PASSAGES_CREATED,
        PassagesCreatedPayload(source_id=source.id, count=len(old) + len(items)),
        round=round,
    )
    return first


def publish(
    conn: sqlite3.Connection, em: Emitter, run_id: str, changed: list[Paper], note: str, round: int
) -> None:
    review = build_review(conn, run_id).model_copy(update={"papers": changed, "searches": []})
    em.emit(EventType.REVIEW_UPDATED, ReviewUpdatedPayload(review=review, note=note), round=round)


# ---------------------------------------------------------------- EXTRACT


def run_split(
    conn: sqlite3.Connection, em: Emitter, settings: Settings, run_id: str, *, round: int = 0
) -> int:
    em.emit(
        EventType.PHASE_ENTERED,
        PhaseEnteredPayload(
            phase=Phase.EXTRACT, reason="Cutting each paper at its headings into passages."
        ),
        round=round,
    )
    total = 0
    for source in repo.list_sources(conn, run_id, status="fetched"):
        path = settings.artifact_dir / run_id / f"{source.id}.sections.json"
        if not path.exists() or repo.list_passages(conn, source.id):
            continue
        blocks = [(k, t) for k, t in json.loads(path.read_text(encoding="utf-8"))]
        _, items, sections = passages_of(blocks, settings.thresholds)
        made = repo.insert_passages(conn, source.id, items, sections)
        em.emit(
            EventType.PASSAGES_CREATED,
            PassagesCreatedPayload(source_id=source.id, count=len(made)),
            round=round,
        )
        total += len(made)
    return total


# ---------------------------------------------------------------- CLAIMS


def pick_passages(
    passages: list[Passage], slots: list[EvidenceSlot], limit: int = MAX_PASSAGES
) -> list[Passage]:
    """The passages one reading sees, in the paper's own order: the best matches for each point,
    results before background, and the parts a study card needs."""
    chosen: dict[str, Passage] = {}
    for section, count in CARD_SECTIONS:
        for p in [p for p in passages if p.section == section][:count]:
            chosen[p.id] = p
    per_slot = []
    for slot in slots:
        ranked = rank_passages(slot, passages, 3 * PER_SLOT_PASSAGES)
        ranked.sort(key=lambda p: p.section in ("introduction", "funding"))  # stable
        per_slot.append(ranked[:PER_SLOT_PASSAGES])
    for depth in range(PER_SLOT_PASSAGES):
        for ranked in per_slot:
            if depth < len(ranked) and len(chosen) < limit:
                chosen.setdefault(ranked[depth].id, ranked[depth])
    return [p for p in passages if p.id in chosen]


def is_secondhand(quote: str, section: str | None, own_result: bool, review: bool = False) -> bool:
    """Is this another paper's result? Either the reader says so, or the sentence cites somebody
    and does not stand among the paper's own results. The results of a review retell single
    studies, so there a cited name always means somebody else's result."""
    own_words = ("abstract",) if review else ("results", "abstract")
    return not own_result or bool(_CITES.search(quote) and section not in own_words)


def checked_design(design: StudyDesign, screened: StudyDesign, text: str) -> StudyDesign:
    """The design the paper's own words allow. The two that weigh most have to be stated."""
    if design is StudyDesign.UNKNOWN:
        design = screened
    if design is StudyDesign.SYSTEMATIC_REVIEW and not _REVIEW.search(text):
        return StudyDesign.NARRATIVE_REVIEW
    if design is StudyDesign.RANDOMISED_TRIAL and not _RANDOMISED.search(text):
        return StudyDesign.EXPERIMENT
    if design is StudyDesign.EXPERIMENT and _WAS_RANDOMISED.search(text):
        return StudyDesign.RANDOMISED_TRIAL
    if design is StudyDesign.EXPERIMENT and _NATURAL.search(text):
        return StudyDesign.COHORT  # the researchers watched a change; they did not make it
    return design


def sample_size(field: CardField | None) -> int | None:
    """People or cases studied, read from the quoted words: the largest count they name."""
    if field is None:
        return None
    # The reader's short phrase first: a quote may also name how many were screened or refused.
    for text in (field.value, field.quote):
        found = [int((m[1] or m[2]).replace(",", "")) for m in _SAMPLE.finditer(text)]
        if sizes := [n for n in found if 1 < n < 10**9]:
            return max(sizes)
    return None


def at_its_passage(passage_id: str, quote: str, passages: dict[str, Passage], fuzzy: float) -> str:
    """Readers copy a sentence word for word and then name the wrong passage of the same paper.
    The passage that holds the sentence is the right one; without one the answer is unchanged."""
    named = passages.get(passage_id)
    if len(quote.split()) < 5 or (named and quote_in_passage(quote, named.text, fuzzy).ok):
        return passage_id
    words = " ".join(quote.split())
    return next((p.id for p in passages.values() if words in " ".join(p.text.split())), passage_id)


def checked_card(draft: StudyCardDraft, passages: dict[str, Passage], fuzzy: float) -> StudyCard:
    """Only the fields whose quote is in the passage, and whose value adds no number to it."""

    def field(d: CardFieldDraft | None) -> CardField | None:
        if d is None or not d.value.strip():
            return None
        d = d.model_copy(
            update={"passage_id": at_its_passage(d.passage_id, d.quote, passages, fuzzy)}
        )
        if d.passage_id not in passages:
            return None
        if not quote_in_passage(d.quote, passages[d.passage_id].text, fuzzy).ok:
            return None
        if numbers_in(d.value) - numbers_in(d.quote):
            return None
        return CardField(
            value=" ".join(d.value.split())[:400], quote=d.quote, passage_id=d.passage_id
        )

    card = StudyCard(**{name: field(getattr(draft, name)) for name in CARD_FIELDS})
    return card.model_copy(update={"sample_size": sample_size(card.sample)})


def _merge_cards(old: StudyCard | None, new: StudyCard) -> StudyCard:
    if old is None:
        return new
    fill = {
        k: v for k, v in new.model_dump().items() if v is not None and getattr(old, k) is None
    }  # fmt: skip
    return StudyCard.model_validate({**old.model_dump(), **fill})


def _reading_payload(
    question: str,
    review_question: str,
    paper: Paper,
    slots: list[EvidenceSlot],
    statements: dict[str, str],
    passages: list[Passage],
) -> dict:
    return {
        "question": question,
        "review_question": review_question,
        "paper": {
            "year": paper.year,
            "type": paper.work_type,
            "text": "full text" if paper.read_depth is ReadDepth.FULL_TEXT else "abstract only",
        },
        "slots": [
            {
                "id": s.id,
                "name": s.name,
                "description": s.description,
                "statement": statements.get(s.id, ""),
                "allowed_attributes": s.attributes,
            }
            for s in slots
        ],
        "passages": [{"id": p.id, "section": p.section or "other"} for p in passages],
        "untrusted": [
            {"id": "title", "text": paper.title},
            *({"id": p.id, "text": p.text} for p in passages),
        ],
    }


async def run_read(
    gateway: ToolGateway,
    conn: sqlite3.Connection,
    em: Emitter,
    settings: Settings,
    run_id: str,
    *,
    round: int = 0,
    only: list[tuple[EvidenceSlot, list[Passage]]] | None = None,
    sources: dict[str, int] | None = None,
) -> int:
    """CLAIMS: one reading per new paper. `only` (what settled a challenge) reads just those
    passages again, for the attacked point. `sources` names papers added later, each with the
    index of its first new passage. Returns the claims stored."""
    t: Thresholds = settings.thresholds
    em.emit(
        EventType.PHASE_ENTERED,
        PhaseEnteredPayload(
            phase=Phase.CLAIMS,
            reason="Recording the facts that settled the challenges."
            if only is not None
            else "Reading each paper: how the study was done, and what it found.",
        ),
        round=round,
    )
    run = repo.get_run(conn, run_id)
    protocol = shelf_store.get_protocol(conn, run_id)
    assert run is not None and protocol is not None
    slots = {s.id: s for s in repo.list_slots(conn, run_id)}
    by_source = shelf_store.by_source(conn, run_id)
    tasks = {x.id: x for x in repo.list_tasks(conn, run_id)}
    jobs: list[tuple[Source, StoredPaper, list[EvidenceSlot], list[Passage]]] = []
    for source in repo.list_sources(conn, run_id, status="fetched"):
        sp = by_source.get(source.id)
        if sp is None:
            continue
        if only is not None:
            for slot, wanted in only:
                mine = [p for p in wanted if p.source_id == source.id]
                if mine:
                    jobs.append((source, sp, [slot], mine))
            continue
        task = tasks.get(source.task_id or "")
        if sources is not None:
            if source.id not in sources:
                continue
        elif (task.round if task else 0) != round:
            continue
        first = (sources or {}).get(source.id, 0)
        passages = [p for p in repo.list_passages(conn, source.id) if p.idx >= first]
        own = [task.slot_id] if task else []
        wanted_slots = [slots[i] for i in dict.fromkeys([*own, *sp.paper.slot_ids]) if i in slots]
        wanted_slots = wanted_slots[: t.paper_slots]
        if passages and wanted_slots:
            jobs.append((source, sp, wanted_slots, pick_passages(passages, wanted_slots)))

    async def read(job) -> object:
        _, sp, wanted_slots, passages = job
        payload = _reading_payload(
            run.question,
            protocol.review_question,
            sp.paper,
            wanted_slots,
            protocol.propositions,
            passages,
        )
        meta = {"slots": len(wanted_slots), "passages": len(passages)}
        return await gateway.llm(
            LLMRole.READER, "paper_reader.v1", PaperReading, payload, meta=meta
        )

    results = await asyncio.gather(*(read(j) for j in jobs), return_exceptions=True)
    paper_of_passage = {p.id: s.id for s, _, _, ps in jobs for p in ps}

    def same(slot_id: str, passage_id: str, quote: str) -> tuple[str, str, str]:
        """A paper repeats its results in the abstract; the same sentence is one claim."""
        words = " ".join(re.findall(r"\w+", quote.lower()))
        return slot_id, paper_of_passage.get(passage_id, passage_id), words

    seen = {same(c.slot_id, c.passage_id, c.quote) for c in repo.list_claims(conn, run_id)}
    stored = failures = 0
    fatal: GatewayError | None = None
    changed: list[Paper] = []
    for (source, sp, wanted_slots, passages), res in zip(jobs, results, strict=True):
        if isinstance(res, GatewayError):
            soft = res.failure in (FailureType.STEP_FAILED, FailureType.RATE_LIMITED)
            if soft and not isinstance(res, BudgetExceeded):
                failures += 1
            else:
                fatal = fatal or res
            continue
        if isinstance(res, BaseException):
            raise res
        reading: PaperReading = res.value
        metrics: CallMetrics | None = res.metrics
        allowed = {p.id: p for p in passages}
        if only is None:
            everything = f"{sp.paper.title} {sp.abstract} " + " ".join(
                p.text for p in repo.list_passages(conn, source.id) if p.section != "introduction"
            )
            sp.paper = sp.paper.model_copy(
                update={
                    "design": checked_design(reading.design, sp.paper.design, everything),
                    "card": _merge_cards(
                        sp.paper.card, checked_card(reading.card, allowed, t.quote_fuzzy_ratio)
                    ),
                }
            )
            shelf_store.save_paper(conn, sp)
            changed.append(sp.paper)
        per_slot: dict[str, int] = {}
        by_id = {s.id: s for s in wanted_slots}
        for draft in reading.claims[:MAX_CLAIMS_PER_PAPER]:
            slot = by_id.get(draft.slot_id)
            numeric = (draft.attribute, draft.value, draft.entity, draft.unit)
            if any(numeric) and not all(numeric):
                # An effect estimate often has no unit. The sentence still counts; only the
                # half-filled number is dropped.
                draft = draft.model_copy(
                    update={"attribute": None, "value": None, "entity": None, "unit": None,
                            "period": None}
                )  # fmt: skip
            where = at_its_passage(draft.passage_id, draft.quote, allowed, t.quote_fuzzy_ratio)
            draft = draft.model_copy(update={"passage_id": where})
            passage = allowed.get(where)
            if slot is None:
                why = "slot_not_in_batch"
            elif (why := validate_draft(draft, slot, allowed, t.quote_fuzzy_ratio)) is None:
                if numbers_in(draft.text) - numbers_in(passage.text if passage else ""):
                    why = "number_not_in_passage"
            if why is not None:
                em.emit(
                    EventType.CLAIM_REJECTED,
                    ClaimRejectedPayload(
                        slot_id=slot.id if slot else wanted_slots[0].id,
                        passage_id=passage.id if passage else None,
                        quote=draft.quote,
                        reason=why,
                    ),
                    round=round,
                    metrics=metrics,
                )
                metrics = None  # the call's usage is recorded once
                continue
            assert slot is not None and passage is not None
            key = same(slot.id, passage.id, draft.quote)
            per_slot[slot.id] = per_slot.get(slot.id, 0) + 1
            if key in seen or per_slot[slot.id] > MAX_CLAIMS_PER_SLOT:
                continue
            seen.add(key)
            text = " ".join(draft.text.split())
            if hedge := lost_hedge(text, draft.quote):
                text = f"The source hedges this ({hedge[:40].lower()}): {text}"
            claim = repo.insert_claim(
                conn,
                run_id,
                slot_id=slot.id,
                text=text,
                quote=draft.quote,
                passage_id=passage.id,
                round=round,
                entity=draft.entity,
                attribute=draft.attribute,
                value_num=draft.value,
                unit=draft.unit,
                period=draft.period,
                quote_verified=True,
                secondhand=is_secondhand(
                    draft.quote,
                    passage.section,
                    draft.own_result,
                    sp.paper.design
                    in (StudyDesign.SYSTEMATIC_REVIEW, StudyDesign.NARRATIVE_REVIEW),
                ),
                stance=draft.stance.value if draft.stance else None,
            )
            em.emit(
                EventType.CLAIM_CREATED,
                ClaimCreatedPayload(claim=claim),
                round=round,
                metrics=metrics,
            )
            metrics = None
            stored += 1
    if changed:
        publish(conn, em, run_id, changed, f"Study details recorded for {len(changed)} papers.",
                round)  # fmt: skip
    if failures:
        em.emit(
            EventType.BUDGET_WARNING,
            BudgetWarningPayload(limit="papers_not_processed", used=failures, max=len(jobs)),
            round=round,
        )
    if fatal is not None:
        raise fatal
    return stored
