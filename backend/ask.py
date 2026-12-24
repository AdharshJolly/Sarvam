"""Questions and word search over finished research (CL-44).

A person often has one more question that the research already covers. `answer` puts it to the
stored passages of that run and nothing else: no search, no page is fetched. Code decides what
survives: every point needs a word-for-word quote from a stored passage, no number that
passage lacks, and an independent judge who finds the passage states it. With nothing left the
answer is "not covered". `search` is plain word search and calls no model.

Both also work over all of a person's finished research at once (CL-47).
"""

from __future__ import annotations

import asyncio
import math
import re
import secrets
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from backend.gateway import GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.llm import LLMRole, llm_from_settings
from backend.pipeline.claims import quote_in_passage
from backend.scholar.identify import title_words
from backend.scholar.read import at_its_passage
from backend.scholar.write import study_labels
from backend.store import papers as paper_store
from backend.store import repo
from backend.store.events import append_event, read_events
from backend.synth.report_verify import numbers_in
from contracts.config import Settings
from contracts.events import EventType, QuestionAnsweredPayload
from contracts.llm import AskDraft, VerdictBatchV2
from contracts.models import (
    AnswerPoint,
    Budget,
    BudgetUsage,
    Mode,
    Paper,
    Passage,
    ReadDepth,
    ResearchAnswer,
    Retraction,
    Run,
    Screening,
    SearchHit,
    SearchResults,
    UnreadPaper,
    Verdict,
)

PASSAGES = 28  # best matching passages sent with a question, about 6,000 tokens
ABSTRACTS = 32  # and passages of abstracts, about as much again
PER_SOURCE = 6  # so that one long paper cannot fill the list
UNREAD = 3
ONLY_REPEATED = "None of the papers read measured this; they only mention earlier research on it."
MAX_RUNS = 60  # finished runs one question or search covers, newest first
ANONYMOUS_QUESTIONS = 20  # for a run nobody owns: no account, so no quota, pays for them
WHOLE = "ALL"  # the judge's name for all quoted passages together, for the short answer
ASK_BUDGET = Budget(
    max_searches=0,
    max_fetches=0,
    max_llm_calls=9,
    max_cost_usd=0.10,
    max_wall_seconds_soft=100,
    max_wall_seconds_hard=120,
)
NOT_USABLE = {Retraction.RETRACTED, Retraction.CONCERN}

_WORD = re.compile(r"[^\W_]+")
_STOP = set(
    "a about all also an and any are as at be been between but by can did do does for from had has"
    " have how i if in into is it its me more most my no not of on or our should so such than that"
    " the their them then there these they this to up was we were what when where which who why"
    " will with would you your say says tell find found paper papers study studies research"
    " evidence result results show shows".split()
)
_ENDINGS = ("ations", "ation", "ingly", "ments", "ment", "ings", "ing", "ies", "ied", "ers", "ed",
            "er", "es", "ly", "s", "e", "y")  # fmt: skip


# ---------------------------------------------------------------- words and ranking


@lru_cache(maxsize=200_000)
def stem(word: str) -> str:
    """The start a word shares with its other forms (sleeping, sleeps); 4 letters or more."""
    # One spelling for randomised and randomized, analyse and analyze, behaviour and behavior.
    word = re.sub(r"is(?=e|i|ation)", "iz", word).replace("lys", "lyz")
    word = word.replace("our", "or") if len(word) > 5 else word
    for end in _ENDINGS:
        if word.endswith(end) and len(word) - len(end) >= 4:
            return word[: -len(end)]
    return word


def terms(text: str) -> list[str]:
    words = [w for w in _WORD.findall(text.lower()) if w not in _STOP]
    return [stem(w) for w in words if len(w) > 1 or w.isdigit()]


@dataclass
class Doc:
    key: str
    group: str  # the source it belongs to
    text: str
    name: str = ""  # the study and its title; found by name, but not shown as its text


def rank(query: str, docs: list[Doc], need: float = 0.0) -> list[tuple[float, Doc]]:
    """BM25. `need` is the share of the query's different words a document must hold.
    Words in double quotes must appear together. Ties keep stored order."""
    phrases = [" ".join(p.lower().split()) for p in re.findall(r'"([^"]+)"', query)]
    phrases = [p for p in phrases if p]
    want = list(dict.fromkeys(terms(query)))
    bags = [Counter(terms(f"{d.name} {d.text}")) for d in docs]
    if not docs or not (want or phrases):
        return []
    sizes = [sum(b.values()) for b in bags]
    average = max(1.0, sum(sizes) / len(sizes))
    weight = {}
    for w in want:
        n = sum(1 for b in bags if w in b)
        weight[w] = math.log(1 + (len(docs) - n + 0.5) / (n + 0.5))
    out = []
    for doc, bag, size in zip(docs, bags, sizes, strict=True):
        if phrases:
            low = " ".join(f"{doc.name} {doc.text}".lower().split())
            if not all(p in low for p in phrases):
                continue
        held = [w for w in want if w in bag]
        if want and (not held and not phrases or len(held) < need * len(want)):
            continue
        score = sum(
            weight[w] * bag[w] * 2.2 / (bag[w] + 1.2 * (0.25 + 0.75 * size / average)) for w in held
        )
        out.append((score, doc))
    out.sort(key=lambda x: -x[0])
    return out


_AUTHOR = re.compile(r"(?<![\w'’-])[A-Z][\w'’-]{1,40},? (?:[A-Z]\.[ -]?){1,3}(?=[,;&(]|\s|$)")


def is_prose(text: str) -> bool:
    """Not an entry of a reference list, which some PDFs carry into the text, and not a stray label.
    The title of a cited paper is not something this paper says."""
    words, authors = len(text.split()), len(_AUTHOR.findall(text))
    return words >= 5 and not (authors >= 5 and authors > 0.04 * words)


# ---------------------------------------------------------------- what a run stored


def paper_key(p: Paper) -> str:
    """The same for one paper wherever it was found."""
    return p.doi or p.arxiv_id or "".join(title_words(p.title))


class Library:
    """The stored text of one run or several, with the name a reader knows each source by. A paper
    that several runs hold has one name, and a passage they share is offered once."""

    def __init__(self, conn: sqlite3.Connection, *runs: Run) -> None:
        self.runs = {r.id: r for r in runs}
        self.papers = [p.paper for r in runs for p in paper_store.list_papers(conn, r.id)]
        one = {paper_key(p): p for p in reversed(self.papers)}
        names = study_labels([one[k] for k in dict.fromkeys(map(paper_key, self.papers))])
        self.labels = {p.id: names[one[paper_key(p)].id] for p in self.papers}
        # A paper one run learned was retracted is no evidence in the others either.
        self.barred = {
            paper_key(p): p.retraction for p in self.papers if p.retraction in NOT_USABLE
        }
        self.read = {paper_key(p) for p in self.papers if p.read_depth is not ReadDepth.NOT_READ}
        self.paper: dict[str, Paper] = {p.source_id: p for p in self.papers if p.source_id}
        self.sources = {s.id: s for r in runs for s in repo.list_sources(conn, r.id)}
        self.passages: dict[str, Passage] = {
            p.id: p for sid in self.sources for p in repo.list_passages(conn, sid)
        }
        first: dict[str, str] = {}
        # passage id -> the first passage with the same text; itself within a single run
        self.copy_of = {
            pid: first.setdefault(p.text, pid) if len(runs) > 1 else pid
            for pid, p in self.passages.items()
        }
        self.claims = [
            c for r in runs for c in repo.list_claims(conn, r.id) if c.status.value != "rejected"
        ]

    def label(self, source_id: str) -> str:
        if paper := self.paper.get(source_id):
            return self.labels[paper.id]
        return self.sources[source_id].domain or self.sources[source_id].url

    def title(self, source_id: str) -> str:
        paper = self.paper.get(source_id)
        return paper.title if paper else ""

    def url(self, source_id: str) -> str:
        paper = self.paper.get(source_id)
        return paper.url if paper else self.sources[source_id].url

    def usable(self, source_id: str) -> bool:
        paper = self.paper.get(source_id)
        return paper is None or (
            paper_key(paper) not in self.barred and paper.screening is not Screening.EXCLUDED
        )

    def run_of(self, source_id: str) -> str:
        return self.sources[source_id].run_id

    def passage_docs(self, *, usable_only: bool) -> list[Doc]:
        return [
            Doc(p.id, p.source_id, p.text, f"{self.label(p.source_id)} {self.title(p.source_id)}")
            for p in self.passages.values()
            if self.copy_of[p.id] == p.id
            and is_prose(p.text)
            and (not usable_only or self.usable(p.source_id))
        ]


def choose_passages(query: str, lib: Library) -> list[Passage]:
    """The passages to answer from: those of the best matching checked statements, then the best
    matching text, with room for several sources before any one of them gets more."""
    claims = [
        Doc(lib.copy_of[c.passage_id], "", f"{c.text} {c.quote}")
        for c in lib.claims
        if c.passage_id in lib.passages
        and lib.usable(lib.passages[lib.copy_of[c.passage_id]].source_id)
    ]
    order = [d.key for _, d in rank(query, claims)[:8]]
    order += [d.key for _, d in rank(query, lib.passage_docs(usable_only=True))]
    order = list(dict.fromkeys(order))
    per: Counter[str] = Counter()
    first, rest = [], []
    for pid in order:
        source = lib.passages[pid].source_id
        per[source] += 1
        (first if per[source] <= PER_SOURCE else rest).append(lib.passages[pid])
    chosen = (first + rest)[:PASSAGES]
    # A paper's discussion praises its result; the figure is in its abstract, which can share few
    # words with the question. So the best matching papers bring their abstracts along.
    have = {p.id for p in chosen}
    sources = dict.fromkeys(lib.passages[pid].source_id for pid in order)
    abstracts = [
        p
        for source in sources
        for p in lib.passages.values()
        if p.source_id == source and p.section == "abstract" and p.id not in have
        if lib.copy_of[p.id] == p.id and is_prose(p.text)
    ]
    return chosen + abstracts[:ABSTRACTS]


def unread_papers(query: str, lib: Library) -> list[UnreadPaper]:
    """Papers the run found but never read whose titles fit the question."""
    by_id = {p.id: p for p in never_read(lib)}
    docs = [Doc(p.id, p.id, p.title) for p in by_id.values() if paper_key(p) not in lib.barred]
    return [
        UnreadPaper(
            paper_id=d.key,
            label=lib.labels[d.key],
            title=d.text,
            url=by_id[d.key].url,
            run_id=by_id[d.key].run_id,
        )
        for _, d in rank(query, docs, need=0.5)[:UNREAD]
    ]


def never_read(lib: Library) -> list[Paper]:
    """Relevant papers that no run here has read, each once."""
    out = {
        paper_key(p): p
        for p in reversed(lib.papers)
        if p.screening is not Screening.EXCLUDED and paper_key(p) not in lib.read
    }
    return list(out.values())[::-1]


# ---------------------------------------------------------------- search


def search(
    conn: sqlite3.Connection, runs: Run | list[Run], query: str, limit: int = 30
) -> SearchResults:
    """Statements first, then passages, then papers that were found but not read."""
    several = isinstance(runs, list)
    lib = Library(conn, *(runs if several else [runs]))
    hits: list[SearchHit] = []
    claims = {c.id: c for c in lib.claims if c.passage_id in lib.passages}
    docs = [
        Doc(
            c.id,
            lib.passages[c.passage_id].source_id,
            f"{c.text} {c.quote}",
            lib.label(lib.passages[c.passage_id].source_id),
        )
        for c in claims.values()
    ]

    def note(source_id: str) -> str:
        paper = lib.paper.get(source_id)
        state = lib.barred.get(paper_key(paper)) if paper else None
        if state is Retraction.RETRACTED:
            return "Retracted. Not used as evidence."
        if state is Retraction.CONCERN:
            return "Under an expression of concern. Not used as evidence."
        return ""

    told: set[tuple[str, str]] = set()
    for _, d in rank(query, docs, need=0.6):
        paper = lib.paper.get(d.group)
        same = (paper_key(paper) if paper else d.group, claims[d.key].quote)
        if several and same in told:
            continue  # two reviews that read one paper quote the same sentence
        told.add(same)
        hits.append(
            SearchHit(
                kind="statement",
                text=claims[d.key].text,
                label=lib.label(d.group),
                title=lib.title(d.group),
                url=lib.url(d.group),
                claim_id=d.key,
                source_id=d.group,
                note=note(d.group),
                run_id=lib.run_of(d.group),
            )
        )
    for _, d in rank(query, lib.passage_docs(usable_only=False), need=0.6):
        hits.append(
            SearchHit(
                kind="passage",
                text=d.text,
                label=lib.label(d.group),
                title=lib.title(d.group),
                url=lib.url(d.group),
                section=lib.passages[d.key].section,
                passage_id=d.key,
                source_id=d.group,
                note=note(d.group),
                run_id=lib.run_of(d.group),
            )
        )
    by_id = {p.id: p for p in lib.papers}
    unread = [
        Doc(p.id, p.id, p.title, f"{lib.labels[p.id]} {' '.join(p.authors)}")
        for p in never_read(lib)
    ]
    for _, d in rank(query, unread, need=0.6):
        hits.append(
            SearchHit(
                kind="paper",
                text=d.text,
                label=lib.labels[d.key],
                url=by_id[d.key].url,
                note="Found but not read.",
                run_id=by_id[d.key].run_id,
            )
        )
    # Every kind keeps a share of the list, so that many passages cannot hide the papers.
    kept: list[SearchHit] = []
    for kind, share in (("statement", 0.35), ("passage", 0.5), ("paper", 0.15)):
        kept += [h for h in hits if h.kind == kind][: max(1, math.ceil(limit * share))]
    quoted = re.findall(r'"([^"]+)"', query)
    # The page marks words by their beginning, so both spellings are listed.
    words = [v for t in terms(query) for v in (t, t.replace("iz", "is"), t.replace("or", "our"))]
    marks = [w for w in (*(" ".join(q.lower().split()) for q in quoted), *words) if w]
    return SearchResults(
        query=query,
        terms=list(dict.fromkeys(marks)),
        total=len(hits),
        hits=kept[:limit],
        runs={r.id: r.question for r in lib.runs.values()} if several else {},
    )


# ---------------------------------------------------------------- answers


def list_answers(
    conn: sqlite3.Connection, run_id: str, reader: str | None = None, *, everything: bool = False
) -> list[ResearchAnswer]:
    """Newest first: the reader's own questions and those asked by nobody signed in. A question
    that failed has no answer; its reason is in the activity log."""
    out = []
    for e in read_events(conn, run_id):
        if e.type is EventType.QUESTION_ANSWERED:
            payload = QuestionAnsweredPayload.model_validate(e.payload)
            if (
                payload.answer
                and not payload.answer.across  # those belong to the person, not to this run
                and (everything or payload.asked_by in (None, reader))
            ):
                out.append(payload.answer)
    return out[::-1]


def list_across(conn: sqlite3.Connection, reader: str) -> list[ResearchAnswer]:
    """What this person asked all of their research, newest first."""
    rows = conn.execute(
        "SELECT payload_json FROM events WHERE type = ?"
        " AND json_extract(payload_json, '$.asked_by') = ?"
        " AND json_extract(payload_json, '$.answer.across') > 0 ORDER BY id DESC LIMIT 100",
        (EventType.QUESTION_ANSWERED.value, reader),
    )
    found = (QuestionAnsweredPayload.model_validate_json(r[0]).answer for r in rows)
    return [a for a in found if a]


def finished_runs(conn: sqlite3.Connection, user_id: str, *, shared: bool) -> list[Run]:
    """The person's own finished live research, newest first. `shared` adds runs without an owner,
    as in the history of an app on one's own computer."""
    rows = conn.execute(
        "SELECT * FROM runs WHERE hidden = 0 AND mode = 'LIVE' AND status IN ('completed','failed')"
        " AND (user_id = ? OR (user_id IS NULL AND ?))"
        " AND EXISTS (SELECT 1 FROM sources s JOIN passages p ON p.source_id = s.id"
        "             WHERE s.run_id = runs.id)"
        " ORDER BY started_at DESC, id DESC LIMIT ?",
        (user_id, shared, MAX_RUNS),
    )
    return [repo.row_to_run(r) for r in rows]


def anonymous_attempts(conn: sqlite3.Connection, run_id: str) -> int:
    """Questions put to a run by nobody signed in, answered or not: each one cost something."""
    return conn.execute(
        "SELECT COUNT(*) FROM events WHERE run_id = ? AND type = ?"
        " AND json_extract(payload_json, '$.asked_by') IS NULL",
        (run_id, EventType.QUESTION_ANSWERED.value),
    ).fetchone()[0]


def _gateway(run: Run, settings: Settings, llm: Any) -> ToolGateway:
    # The reserve that `quality_v2` keeps for writing a report has no use here.
    plain = settings.thresholds.model_copy(update={"quality_v2": False, "trusted_sources": False})
    return ToolGateway(
        settings=settings.model_copy(update={"thresholds": plain}),
        budget=ASK_BUDGET,
        mode=Mode.LIVE,
        llm=llm or llm_from_settings(settings),
        run_id=run.id,
    )


async def _draft(
    gateway: ToolGateway, about: str, question: str, passages: list[Passage], lib: Library
) -> AskDraft:
    got = await gateway.llm(
        LLMRole.ANSWERER,
        "answerer.v1",
        AskDraft,
        {
            "question": question,
            "research_question": about,
            "untrusted": [
                {"id": p.id, "text": f"[{_heading(lib, p)}]\n{p.text}"} for p in passages
            ],
        },
    )
    return got.value


def _heading(lib: Library, p: Passage) -> str:
    parts = [lib.label(p.source_id), lib.title(p.source_id), p.section or ""]
    return ". ".join(x.replace("]", ")").replace("[", "(") for x in parts if x)


def quoted_points(draft: AskDraft, sent: list[Passage], lib: Library, fuzzy: float):
    """The points whose quote is in a passage of the source they name and whose numbers are too."""
    offered = {p.id: p for p in sent}
    out: list[AnswerPoint] = []
    for d in draft.points[:6]:
        named = offered.get(d.passage_id)
        if named is None or not d.text.strip():
            continue
        same = {p.id: p for p in lib.passages.values() if p.source_id == named.source_id}
        passage = same[at_its_passage(d.passage_id, d.quote, same, fuzzy)]
        if not quote_in_passage(d.quote, passage.text, fuzzy).ok:
            continue
        if not numbers_in(d.text) <= numbers_in(passage.text):
            continue
        out.append(
            AnswerPoint(
                text=" ".join(d.text.split()),
                quote=" ".join(d.quote.split()),
                passage_id=passage.id,
                source_id=passage.source_id,
                label=lib.label(passage.source_id),
                title=lib.title(passage.source_id),
                url=lib.url(passage.source_id),
                section=passage.section,
                secondhand=not d.own_result or passage.section == "introduction",
                run_id=lib.run_of(passage.source_id),
            )
        )
    return sorted(out, key=lambda p: p.secondhand)  # own results first, else as given


async def _judged(
    gateway: ToolGateway, question: str, short: str, points: list[AnswerPoint], lib: Library
) -> tuple[str, list[AnswerPoint]]:
    """What an independent judge, who sees only the passages, finds stated in them. A point it
    does not mention is not judged, and so not shown."""
    pairs = [
        {"claim_id": f"A{i}", "claim_text": p.text, "passage_id": p.passage_id, "needed": question}
        for i, p in enumerate(points, 1)
    ]
    ids = dict.fromkeys(p.passage_id for p in points)
    untrusted = [{"id": pid, "text": lib.passages[pid].text} for pid in ids]
    quotes = "\n".join(p.quote for p in points)
    if short and numbers_in(short) <= numbers_in(quotes):
        pairs.append(
            {"claim_id": "A0", "claim_text": short, "passage_id": WHOLE, "needed": question}
        )
        untrusted.append({"id": WHOLE, "text": quotes})
    got = await gateway.llm(
        LLMRole.VERIFIER,
        "paper_verifier.v1",
        VerdictBatchV2,
        {"question": question, "pairs": pairs, "untrusted": untrusted},
    )
    named = {p["claim_id"]: p["passage_id"] for p in pairs}
    good = {
        v.claim_id
        for v in got.value.verdicts
        if v.verdict is Verdict.SUPPORTS
        and v.relevance != "off_topic"
        and named.get(v.claim_id) == v.passage_id
    }
    kept = [p for i, p in enumerate(points, 1) if f"A{i}" in good]
    return (short if "A0" in good else ""), kept


async def answer(
    conn: sqlite3.Connection,
    run: Run,
    question: str,
    settings: Settings,
    *,
    llm: Any = None,
    asked_by: str | None = None,
    across: list[Run] | None = None,
) -> ResearchAnswer:
    """Answer one question from the run's stored passages, or from those of all runs in `across`.
    The event records the outcome and the cost, also when it fails; a typed GatewayError then goes
    on to the caller. A question to several runs is on record with `run`, the newest of them."""
    lib = Library(conn, *(across or [run]))
    about = " | ".join(r.question[:200] for r in (across or [])[:15]) if across else run.question
    gateway: ToolGateway | None = None
    result: ResearchAnswer | None = None
    failed: GatewayError | None = None
    try:
        sent = await asyncio.to_thread(choose_passages, question, lib)
        draft = AskDraft(covered="no")
        points: list[AnswerPoint] = []
        words = question
        if (
            lib.passages and not sent
        ):  # none shares a word with the question: let the model see some
            sent = [lib.passages[d.key] for d in lib.passage_docs(usable_only=True)][:PASSAGES]
        if sent:
            gateway = _gateway(run, settings, llm)
            fuzzy = settings.thresholds.quote_fuzzy_ratio
            draft = await _draft(gateway, about, question, sent, lib)
            points = quoted_points(draft, sent, lib, fuzzy)
            if draft.covered == "no" and draft.search_words:
                # The papers may use other words than the person did: look once more with those.
                words = f"{question} {' '.join(w[:60] for w in draft.search_words[:8])}"
                more = await asyncio.to_thread(choose_passages, words.replace('"', " "), lib)
                if {p.id for p in more} - {p.id for p in sent}:
                    draft = await _draft(gateway, about, question, more, lib)
                    points = quoted_points(draft, more, lib, fuzzy)
        offered = 0 if draft.covered == "no" else len(draft.points[:6])
        short = " ".join(draft.short.split())
        if draft.covered == "no":
            points = []
        elif points and gateway:
            short, points = await _judged(gateway, question, short, points, lib)
        covered = draft.covered if points else "no"
        missing = " ".join(draft.missing.split())
        if points and all(p.secondhand for p in points):
            covered, missing = "partly", missing or ONLY_REPEATED
        if covered == "yes" and not short and len(points) < offered:
            covered = "partly"  # part of what made it a full answer did not hold
        result = ResearchAnswer(
            id=f"Q{secrets.token_hex(4)}",
            run_id=run.id,
            question=question,
            asked_at=datetime.now(UTC),
            covered=covered,
            short=short if points else "",
            points=points,
            missing=missing if covered != "yes" else "",
            removed=offered - len(points),
            unread=unread_papers(words, lib) if covered != "yes" else [],
            passages_searched=len(lib.passage_docs(usable_only=True)),
            cost_usd=gateway.usage().cost_usd if gateway and gateway.usage().cost_known else None,
            across=len(across or []),
        )
        return result
    except GatewayError as exc:
        failed = exc
        raise
    finally:
        if result or failed:
            usage = gateway.usage() if gateway else None
            payload = QuestionAnsweredPayload(
                question=question,
                asked_by=asked_by,
                answer=result,
                failure=failed.failure if failed else None,
                message=failed.message if failed else "",
            )
            _record(conn, run, payload, usage)


def _record(
    conn: sqlite3.Connection, run: Run, payload: QuestionAnsweredPayload, usage: BudgetUsage | None
) -> None:
    """Store the outcome. An account deleted while its question was being answered leaves only the
    cost: the check and the write are one transaction, so a deletion cannot fall between them."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        owner = conn.execute("SELECT user_id FROM runs WHERE id = ?", (run.id,)).fetchone()
        known = (
            payload.asked_by is None
            or conn.execute("SELECT 1 FROM users WHERE id = ?", (payload.asked_by,)).fetchone()
        )
        if not known or owner["user_id"] != run.user_id:
            payload = QuestionAnsweredPayload(question="", message="account deleted")
        append_event(
            conn,
            run.id,
            EventType.QUESTION_ANSWERED,
            payload=payload.model_dump(mode="json"),
            tokens=usage.tokens if usage else None,
            cost_usd=usage.cost_usd if usage and usage.cost_known else None,
        )
    except BaseException:
        conn.rollback()
        raise
