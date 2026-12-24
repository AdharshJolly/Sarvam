"""Writing the literature review (CL-41): the model drafts from verified claims, code checks every
sentence, an independent judge reads it against the claims, and code lays out the document with the
tables, the method and the reference list. References come from stored records, never a model.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter
from dataclasses import replace

from backend.gateway import GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.llm import LLMRole
from backend.intel.stop import HARD_LIMITS, coverage_states, latest_round
from backend.scholar.judge import _START, design_label, directions, disputed, short_name
from backend.scholar.review import build_review
from backend.store import papers as shelf_store
from backend.store import repo
from backend.store.emit import Emitter
from backend.synth.check import check_report
from backend.synth.render import _cell, _sentence, verify_citations
from backend.synth.report_verify import (
    VerifiedFinding,
    VerifiedReport,
    allowed_numbers,
    numbers_in,
    unsupported_numbers,
    verify_report,
)
from backend.synth.writer import (
    NO_CLAIMS_SUMMARY,
    clean_draft,
    deterministic_draft,
    eligible_claims,
)
from contracts.events import (
    BudgetWarningPayload,
    EventType,
    PhaseEnteredPayload,
    ReportDraftPayload,
    ReportVerifiedPayload,
)
from contracts.glossary import CHALLENGE_PENDING, entry
from contracts.llm import ReportDraft, ReportDraftV2, ReportFindingDraft, ReportSectionDraft
from contracts.models import (
    CertaintyLabel,
    Claim,
    Dimension,
    FailureType,
    Paper,
    PaperVersion,
    Phase,
    ReadDepth,
    Retraction,
    Review,
    Run,
    Screening,
    StopDecision,
    Strength,
    StudyDesign,
)

# Kinds of study that can carry a causal sentence.
CAUSAL_DESIGNS = {
    StudyDesign.SYSTEMATIC_REVIEW,
    StudyDesign.RANDOMISED_TRIAL,
    StudyDesign.EXPERIMENT,
    StudyDesign.BENCHMARK,
}
_CAUSAL = re.compile(
    r"\b(caus(es?|ed|ing)|reduc(es?|ed)|improv(es?|ed)|leads? to|led to|prevent(s|ed)?"
    r"|result(s|ed)? in|increas(es|ed) the|decreas(es|ed) the|lower(s|ed) the|raises? the)\b",
    re.I,
)
STRENGTH_WORDS = {
    Strength.HIGH: "High",
    Strength.MODERATE: "Moderate",
    Strength.LOW: "Low",
    Strength.VERY_LOW: "Very low",
    Strength.NONE: "No evidence",
}
MAX_LIMITATIONS = 10
MAX_WRITER_CLAIMS = 90


# ---------------------------------------------------------------- names and references


def study_labels(papers: list[Paper]) -> dict[str, str]:
    """A unique name per paper: `Smith et al. 2020a` and `2020b` when two would be the same."""
    names = {p.id: short_name(p) for p in papers}
    repeated = {n for n, k in Counter(names.values()).items() if k > 1}
    seen: Counter[str] = Counter()
    for pid, name in names.items():
        if name in repeated:
            names[pid] = f"{name}{chr(ord('a') + seen[name] % 26)}"
            seen[name] += 1
    return names


def _initials(author: str) -> str:
    who, _, given = author.partition(",")
    letters = " ".join(f"{w[0].upper()}." for w in re.findall(r"[^\W\d_][\w'’-]*", given))
    return f"{who.strip()}, {letters}" if letters else who.strip()


def reference(paper: Paper, label: str = "") -> str:
    """The paper in author-date style. `label` supplies the a/b of a repeated author and year."""
    names = [_initials(a) for a in paper.authors]
    if len(names) > 20:
        who = ", ".join(names[:19]) + ", ... " + names[-1]
    elif len(names) > 1:
        who = ", ".join(names[:-1]) + ", & " + names[-1]
    else:
        who = names[0] if names else ""
    letter = m[1] if (m := re.search(r"\d{4}([a-z])$", label)) else ""
    year = f"({paper.year}{letter})" if paper.year else "(n.d.)"
    title = paper.title.rstrip(".")
    title += "" if title.endswith(("?", "!")) else "."
    place = ""
    if paper.venue:
        place = paper.venue
        if paper.volume:
            place += f", {paper.volume}" + (f"({paper.issue})" if paper.issue else "")
        if paper.pages:
            place += f", {paper.pages}"
        place += "."
    link = f"https://doi.org/{paper.doi}" if paper.doi else paper.url
    link = link or "Read from a file added by the reader."
    parts = [who, f"{year}.", title, place]
    if paper.version is PaperVersion.PREPRINT:
        parts.append("Preprint.")
    parts.append(link)
    if paper.retraction in (Retraction.CONCERN, Retraction.CORRECTED) and paper.retraction_note:
        parts.append(f"[{paper.retraction_note}]")
    return " ".join(p for p in parts if p)


# ---------------------------------------------------------------- the writer


def paper_of_claims(conn: sqlite3.Connection, run_id: str, claims: list[Claim]) -> dict[str, Paper]:
    by_source = shelf_store.by_source(conn, run_id)
    out = {}
    for c in claims:
        passage = repo.get_passage(conn, c.passage_id)
        if passage and passage.source_id in by_source:
            out[c.id] = by_source[passage.source_id].paper
    return out


def usable_claims(conn: sqlite3.Connection, run_id: str) -> tuple[list[Claim], dict[str, Paper]]:
    """What the review may be written from: verified results of the papers themselves. A result one
    paper reports about another, or from a paper under a cloud, never gets this far."""
    claims = [c for c in eligible_claims(conn, run_id) if not c.secondhand]
    paper = paper_of_claims(conn, run_id, claims)
    out = {Retraction.RETRACTED, Retraction.CONCERN}
    claims = [c for c in claims if c.id in paper and paper[c.id].retraction not in out]
    return claims, {c.id: paper[c.id] for c in claims}


def _best_first(claims: list[Claim], paper: dict[str, Paper]) -> list[Claim]:
    """At most MAX_WRITER_CLAIMS, the stronger designs first, in their stored order."""
    if len(claims) <= MAX_WRITER_CLAIMS:
        return claims
    rank = sorted(
        claims,
        key=lambda c: (
            -_START[paper[c.id].design],
            paper[c.id].read_depth is not ReadDepth.FULL_TEXT,
        ),
    )
    keep = {c.id for c in rank[:MAX_WRITER_CLAIMS]}
    return [c for c in claims if c.id in keep]


async def draft_review(
    gateway: ToolGateway,
    conn: sqlite3.Connection,
    run: Run,
    review: Review,
    claims: list[Claim],
    paper: dict[str, Paper],
    labels: dict[str, str],
    note: str | None,
):
    """(draft, dropped sentences, metrics, why the text had to be built without the writer)"""
    slots = {s.id: s for s in repo.list_slots(conn, run.id)}
    dims = repo.list_dimensions(conn, run.id)
    if not claims:
        return ReportDraft(decision_summary=NO_CLAIMS_SUMMARY), [], None, None
    protocol = review.protocol
    ways = ("studies_for", "studies_against", "studies_no_effect", "studies_mixed")
    chosen = _best_first(claims, paper)
    cited = list({paper[c.id].id: paper[c.id] for c in chosen}.values())
    limited = {p.id for p in [p for p in cited if p.card and p.card.limitations][:MAX_LIMITATIONS]}

    def about(p: Paper) -> str:
        """Names and words that come from the paper or its index record."""
        said = f"\nLimits its authors state: {p.card.limitations.quote}" if p.id in limited else ""
        return f"Study: {labels[p.id]}{said}"

    payload = {
        "question": run.question,
        "review_question": protocol.review_question if protocol else run.question,
        "dimensions": [{"id": d.id, "name": d.name} for d in dims],
        "points": [
            {
                "slot_id": s.slot_id,
                "dimension_id": slots[s.slot_id].dimension_id,
                "name": slots[s.slot_id].name,
                "statement": protocol.propositions.get(s.slot_id, "") if protocol else "",
                "strength": s.strength.value,
                "reasons": s.reasons,
                "studies": {"all": s.studies, **{w.removeprefix("studies_"): getattr(s, w)
                                                 for w in ways}},
            }
            for s in review.strength
        ],
        "claims": [
            {
                "id": c.id,
                "slot_id": c.slot_id,
                "dimension_id": slots[c.slot_id].dimension_id if c.slot_id in slots else "",
                "paper_id": paper[c.id].id,
                "design": design_label(paper[c.id].design),
                "participants": paper[c.id].card.sample_size if paper[c.id].card else None,
                "read": "full text"
                if paper[c.id].read_depth is ReadDepth.FULL_TEXT
                else "abstract only",
                "peer_reviewed": paper[c.id].version is PaperVersion.PUBLISHED,
                "stance": c.stance.value if c.stance else None,
            }
            for c in chosen
        ],
        "challenges": [
            {"attack": c.attack, "outcome": c.outcome.value if c.outcome else "not completed"}
            for c in repo.list_challenges(conn, run.id)
        ],
        "untrusted": [
            *({"id": c.id, "text": c.text} for c in chosen),
            *({"id": p.id, "text": about(p)} for p in cited),
        ],
    }  # fmt: skip
    try:
        res = await gateway.llm(LLMRole.WRITER, "paper_writer.v1", ReportDraftV2, payload)
    except GatewayError as exc:
        reason = f"{exc.failure.value}: {exc.message or 'writer unavailable'}"
        summary = (
            f"The text of the review could not be written ({reason}). The verified results of the "
            "studies are listed below."
        )
        draft = deterministic_draft(claims, slots, f"{note} {summary}" if note else summary)
        return draft, [], None, reason
    draft, dropped = clean_draft(res.value, claims, dims)
    if not draft.open_questions:
        weak = [s for s in review.strength if s.strength not in (Strength.HIGH, Strength.MODERATE)]
        draft = draft.model_copy(
            update={
                "open_questions": [
                    f"{slots[s.slot_id].name}: stronger or additional studies are needed."
                    for s in weak[:4]
                ]
            }
        )
    return draft, dropped, res.metrics, None


MAX_RESTORED = 6


def _sample_numbers(p: Paper) -> set[str]:
    """How many were studied, from the paper's checked study details."""
    if p.card is None:
        return set()
    said = f"{p.card.sample.value} {p.card.sample.quote}" if p.card.sample else ""
    return numbers_in(f"{said} {p.card.sample_size or ''}")


def restore_results(
    draft: ReportDraft,
    claims: list[Claim],
    paper: dict[str, Paper],
    dims: list[Dimension],
    dim_of: dict[str, str],
    allowed: set[str],
) -> tuple[ReportDraft, list[str]]:
    """A sentence with a number its studies do not state cannot stay, but the results it was about
    must not vanish with it: each is given in its own checked words. The same goes for a part of
    the question the writer left out. Returns the draft and the sentences replaced."""
    by_id = {c.id: c for c in claims}
    replaced: list[str] = []

    def in_own_words(ids: list[str]) -> list[ReportFindingDraft]:
        return [ReportFindingDraft(text=by_id[i].text, claim_ids=[i]) for i in ids[:MAX_RESTORED]]

    sections = []
    for s in draft.sections:
        findings: list[ReportFindingDraft] = []
        for f in s.findings:
            ids = [i for i in dict.fromkeys(f.claim_ids) if i in by_id]
            known = set(allowed).union(*(_sample_numbers(paper[i]) for i in ids))
            known |= {str(paper[i].year) for i in ids}
            if ids and unsupported_numbers(f.text, [by_id[i] for i in ids], known):
                replaced.append(f.text)
                findings += in_own_words(ids)
            else:
                findings.append(f)
        sections.append(s.model_copy(update={"findings": findings}))
    told = {s.dimension_id for s in sections if any(f.claim_ids for f in s.findings)}
    for d in dims:
        ids = [c.id for c in claims if dim_of.get(c.slot_id) == d.id]
        if ids and d.id not in told:
            sections = [s for s in sections if s.dimension_id != d.id]
            sections.append(
                ReportSectionDraft(dimension_id=d.id, heading=d.name, findings=in_own_words(ids))
            )
    return draft.model_copy(update={"sections": sections}), replaced


def soften(report: VerifiedReport, paper: dict[str, Paper]) -> VerifiedReport:
    """A causal sentence that rests only on observational studies, or a finding read from abstracts
    alone, is never shown as well supported."""

    def one(f: VerifiedFinding) -> VerifiedFinding:
        if f.certainty is not CertaintyLabel.SUPPORTED:
            return f
        cited = [paper[i] for i in f.claim_ids if i in paper]
        causal = _CAUSAL.search(f.text) and not any(p.design in CAUSAL_DESIGNS for p in cited)
        thin = all(p.read_depth is not ReadDepth.FULL_TEXT for p in cited)
        return replace(f, certainty=CertaintyLabel.SINGLE_ORIGIN) if causal or thin else f

    return replace(
        report,
        sections=[replace(s, findings=tuple(one(f) for f in s.findings)) for s in report.sections],
    )


# ---------------------------------------------------------------- the document


def _clean(text: str) -> str:
    """Outside words (a paper's, an index's, the model's) without anything that reads as one of our
    own markers. Repeated until nothing changes, so no removal can put a new marker together."""
    text = text.translate({ord("{"): "(", ord("}"): ")"})
    while (cleaned := _sentence(text)) != text:
        text = cleaned
    return text


def _table(head: list[str], rows: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    return (
        out
        + ["| " + " | ".join(_cell(_clean(c)) or "-" for c in row) + " |" for row in rows]
        + [""]
    )


def _caveat(text: str) -> str:
    """The stop policy writes "1 challenge(s)"; only its own phrases are changed here."""
    for noun in ("challenge", "open conflict"):
        text = re.sub(rf"^1 of 1 {noun}\(s\)|^1 {noun}\(s\)", lambda m: m[0][:-3], text)
        text = text.replace(f"{noun}(s)", f"{noun}s", 1)
    return _clean(text.replace("ritical slot(s)", "ritical points", 1))


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def method_lines(review: Review, run: Run) -> list[str]:
    """How the review was done, from the stored log. The counts follow a PRISMA diagram."""
    c, p = review.counts, review.protocol
    names = {"openalex": "OpenAlex", "europepmc": "Europe PMC", "arxiv": "arXiv"}
    used = list(dict.fromkeys(names.get(s.provider, s.provider) for s in review.searches))
    lines = []
    if p:
        lines.append(f"- Review question: {_clean(p.review_question)}")
        if p.include:
            lines.append(f"- Included: {_clean('; '.join(p.include))}")
        if p.exclude:
            lines.append(f"- Excluded: {_clean('; '.join(p.exclude))}")
        if p.year_from or p.year_to:
            lines.append(f"- Publication years: {p.year_from or 'any'} to {p.year_to or 'today'}")
    when = run.started_at.date().isoformat()
    links = [s for s in review.searches if s.kind in ("references", "citations")]
    asked = _plural(len(review.searches) - len(links), "query", "queries")
    follow = ", then followed the references and citations of the best matches" if links else ""
    lines.append(f"- Searched {', '.join(used) or 'no index'} on {when} with {asked}{follow}.")
    if failed := [s for s in review.searches if s.failure]:
        lines.append(f"- {_plural(len(failed), 'query', 'queries')} failed and returned nothing.")
    lines.append(
        f"- {c.found} records found, {c.unique} distinct papers, {c.excluded} excluded, "
        f"{c.relevant_not_read} relevant but not read, {c.not_retrieved} without any usable text, "
        f"{c.read_full_text} read in full, {c.read_abstract} read as abstracts only."
    )
    if c.excluded_reasons:
        why = ", ".join(f"{k.lower()} ({n})" for k, n in sorted(c.excluded_reasons.items()))
        lines.append(f"- Reasons for exclusion: {why}.")
    read = [x for x in review.papers if x.read_depth is not ReadDepth.NOT_READ]
    checked = sum(x.retraction is not Retraction.UNCHECKED for x in read)
    lines.append(
        f"- Retraction check: {checked} of {len(read)} papers read were checked against Crossref, "
        "Europe PMC, arXiv or OpenAlex."
    )
    lines.append(
        "- Screening, reading and drafting were done by a language model. Code checked every quote "
        "against the stored text of the paper, every number against the cited results, and every "
        "reference against the index records. No person has reviewed this document."
    )
    return lines


def limits(review: Review) -> list[str]:
    """What a reader must know before relying on this review."""
    c = review.counts
    read = [p for p in review.papers if p.read_depth is not ReadDepth.NOT_READ]
    out = []
    if c.read_abstract:
        out.append(
            f"{c.read_abstract} of {len(read)} papers could be read only as abstracts, which leave "
            "out methods, limitations and unfavourable results."
        )
    if c.relevant_not_read:
        out.append(f"{c.relevant_not_read} more relevant papers were found but not read.")
    if n := c.excluded_reasons.get("Not screened, ranked too low"):
        out.append(f"{n} lower-ranked search results were not screened.")
    preprints = sum(p.version is PaperVersion.PREPRINT for p in read)
    if preprints:
        out.append(f"{_plural(preprints, 'paper is a preprint', 'papers are preprints')} "
                   "that had not been peer reviewed.")  # fmt: skip
    unchecked = sum(p.retraction is Retraction.UNCHECKED for p in read)
    if unchecked:
        out.append(
            f"{_plural(unchecked, 'paper', 'papers')} could not be checked for a retraction."
        )
    if n := sum(p.retraction is Retraction.CONCERN for p in read):
        who = _plural(
            n,
            "paper under an expression of concern was",
            "papers under an expression of concern were",
        )
        out.append(f"{who} read but not used as evidence.")
    if n := c.excluded_reasons.get("Retracted"):
        out.append(
            f"{_plural(n, 'retracted paper was', 'retracted papers were')} found and left out."
        )
    out.append(
        "One automated search is not a registered systematic review: subscription databases, books "
        "and most work not in English are missing."
    )
    return out


def render_review(
    conn: sqlite3.Connection,
    run: Run,
    review: Review,
    report: VerifiedReport,
    claims: list[Claim],
    paper: dict[str, Paper],
    labels: dict[str, str],
    decision: StopDecision,
    degraded: str | None,
) -> str:
    dims = repo.list_dimensions(conn, run.id)
    slots = {s.id: s for s in repo.list_slots(conn, run.id)}
    dim_name = {d.id: d.name for d in dims}
    lines = [f"# {_clean(run.question)}", ""]
    if report.bottom_line:
        lines += ["## Answer", "", _clean(report.bottom_line), ""]
    lines += ["## Summary of the evidence", ""]
    lines += [_clean(report.decision_summary) or "No summary was produced.", ""]
    verdict = entry("final_state", decision.state.value)
    stop = entry("termination_reason", decision.termination_reason.value)
    lines += [f"**{verdict.label}.** {verdict.meaning}", ""]
    lines += [f"Why the research stopped: {stop.label}. {stop.meaning}", ""]
    if decision.caveats:
        lines += [f"- {_caveat(c)}" for c in decision.caveats] + [""]

    lines += ["## What the studies show", ""]
    sections = {s.dimension_id: s for s in report.sections}
    for d in dims:
        lines.append(f"### {_clean(d.name)}")
        section = sections.get(d.id)
        if section is None or not section.findings:
            lines += ["- No study with a usable result was found for this part.", ""]
            continue
        for f in section.findings:
            marks = " ".join(f"[{i}]" for i in f.claim_ids)
            lines.append(f"- {_clean(f.text)} {marks} {{{{certainty:{f.certainty.value}}}}}")
        lines.append("")

    lines += ["## Strength of the evidence", ""]
    lines += _table(
        ["Point", "Strength", "Studies", "Which way they point", "Why"],
        [
            [
                f"{slots[s.slot_id].name} ({dim_name.get(slots[s.slot_id].dimension_id, '')})",
                STRENGTH_WORDS[s.strength],
                str(s.studies),
                directions(s.model_dump()) or "-",
                " ".join(s.reasons),
            ]
            for s in review.strength
        ],
    )
    lines.append(
        "Strength is worked out by fixed rules from the design, number, size and agreement of the "
        "studies. It is a guide, not a formal GRADE rating."
    )
    lines.append("")

    lines += ["## Where the studies disagree", ""]
    split = [s for s in review.strength if disputed(s.model_dump())]
    for s in split:
        statement = review.protocol.propositions.get(s.slot_id) if review.protocol else None
        lines.append(
            f"- {_clean(statement or slots[s.slot_id].name).rstrip('.')}: "
            f"{directions(s.model_dump())}."
        )
        sides = (
            ("for", "For"),
            ("against", "Against"),
            ("no_effect", "No effect"),
            ("mixed", "Mixed"),
        )
        for side, word in sides:
            ids = [c.id for c in claims if c.slot_id == s.slot_id and c.stance == side][:4]
            if ids:
                who = "; ".join(dict.fromkeys(labels[paper[i].id] for i in ids))
                lines.append(f"- {word}: {who}. {' '.join(f'[{i}]' for i in ids)}")
    if not split:
        lines.append("- No point had studies on opposite sides.")
    lines.append("")

    if report.open_questions:
        lines += ["## Gaps in the research", ""]
        lines += [f"- {_clean(q)}" for q in report.open_questions] + [""]

    lines += ["## What could change this answer", ""]
    challenges = repo.list_challenges(conn, run.id)
    for ch in challenges:
        key = ch.outcome.value if ch.outcome else CHALLENGE_PENDING
        change = f" It would change the conclusion if: {_clean(ch.would_change_if)}"
        lines.append(
            f"- Attack ({entry('challenge_outcome', key).label.lower()}): "
            f"{_clean(ch.attack).rstrip('.')}.{change if ch.would_change_if else ''}"
        )
    if not challenges:
        lines.append(
            "- No challenge was completed, so this review did not test its own conclusion."
        )
    lines.append("")

    lines += ["## Limits of this review", ""] + [f"- {x}" for x in limits(review)] + [""]
    lines += ["## How this review was done", ""] + method_lines(review, run) + [""]

    read = [p for p in review.papers if p.read_depth is not ReadDepth.NOT_READ
            and p.screening is Screening.INCLUDED]  # fmt: skip
    cited = {p.id for p in paper.values()} & _cited_ids(report, paper)
    first: dict[str, str] = {}
    for c in claims:
        first.setdefault(paper[c.id].id, c.text)
    lines += ["## Studies read", ""]
    if read:
        lines += _table(
            ["Study", "Design", "Participants or data", "Main result", "Read", "Cited"],
            [
                [
                    labels[p.id],
                    design_label(p.design),
                    (p.card.sample.value if p.card and p.card.sample else "not reported"),
                    p.card.result.value
                    if p.card and p.card.result
                    else first.get(p.id, "not reported"),
                    "full text" if p.read_depth is ReadDepth.FULL_TEXT else "abstract only",
                    "yes" if p.id in cited else "no",
                ]
                for p in sorted(read, key=lambda p: labels[p.id].lower())
            ],
        )
    else:
        lines += ["No paper could be read.", ""]
    lines += ["## References", ""]
    listed = [p for p in review.papers if p.id in cited]
    for p in sorted(listed, key=lambda p: reference(p, labels[p.id]).lower()):
        lines.append(f"- {_plain_line(reference(p, labels[p.id]))}")
    if not listed:
        lines.append("- No study is cited because no finding survived the checks.")
    lines.append("")
    if degraded:
        lines += [f"Narrative writer unavailable: {_clean(degraded)}", ""]
    return "\n".join(lines)


def _plain_line(text: str) -> str:
    """A reference on one line, without anything that reads as a citation marker."""
    text = " ".join(text.split()).translate({ord("{"): "(", ord("}"): ")"})
    return re.sub(r"\[(C\d+)\]", r"(\1)", text)


def _cited_ids(report: VerifiedReport, paper: dict[str, Paper]) -> set[str]:
    return {
        paper[i].id for s in report.sections for f in s.findings for i in f.claim_ids if i in paper
    }


async def synthesize_review(
    gateway: ToolGateway,
    conn: sqlite3.Connection,
    em: Emitter,
    run: Run,
    decision: StopDecision,
    round: int = 0,
    *,
    or_fail: bool = False,
) -> None:
    """SYNTHESIZE. With `or_fail` a review the writer could not write raises instead of being
    stored: an earlier, complete one is still there (CL-46)."""
    code = decision.termination_reason
    early = code.value if code in HARD_LIMITS else None
    em.emit(
        EventType.PHASE_ENTERED,
        PhaseEnteredPayload(
            phase=Phase.SYNTHESIZE,
            reason=f"Wrap-up ({early}): writing the review from the studies already read."
            if early
            else "Writing the review from the verified results.",
        ),
        round=round,
    )
    review = build_review(conn, run.id)
    claims, paper = usable_claims(conn, run.id)
    labels = study_labels([p for p in review.papers if p.read_depth is not ReadDepth.NOT_READ])
    note = f"Wrap-up ({early})." if early else None
    draft, dropped, metrics, degraded = await draft_review(
        gateway, conn, run, review, claims, paper, labels, note
    )
    if degraded and or_fail:
        why = re.sub(r"^[A-Z_]+: ", "", degraded)  # the reader gets the reason, not the code
        raise GatewayError(FailureType.STEP_FAILED, f"the new version could not be written ({why})")
    split = {s.slot_id for s in review.strength if disputed(s.model_dump())}
    dims = repo.list_dimensions(conn, run.id)
    dim_of = {s.id: s.dimension_id for s in repo.list_slots(conn, run.id)}
    draft, replaced = restore_results(draft, claims, paper, dims, dim_of, allowed_numbers(run))
    dropped = [*dropped, *replaced]
    verified = verify_report(
        draft,
        claims,
        repo.list_dimensions(conn, run.id),
        coverage_states(conn, run.id, latest_round(conn, run.id)),
        allowed_numbers(run),
        source_years={i: p.year for i, p in paper.items() if p.year},
        source_numbers={i: _sample_numbers(p) for i, p in paper.items()},
        disputed={c.id for c in claims if c.slot_id in split},
    )
    if degraded is None:
        verified, unjudged = await check_report(gateway, conn, verified, claims)
        if unjudged:
            em.emit(
                EventType.BUDGET_WARNING,
                BudgetWarningPayload(limit="report_check_incomplete", used=unjudged, max=unjudged),
                round=round,
            )
    verified = soften(verified, paper)
    dropped = [*dropped, *verified.dropped]
    markdown = render_review(conn, run, review, verified, claims, paper, labels, decision, degraded)
    verify_citations(conn, run.id, markdown)  # raises rather than ship a bad citation
    report = repo.insert_report(
        conn,
        run.id,
        markdown=markdown,
        dropped_sentences=dropped,
        certainty_state=decision.state.value,
    )
    em.emit(
        EventType.REPORT_DRAFT,
        ReportDraftPayload(version=report.version),
        round=round,
        metrics=metrics,
    )
    em.emit(
        EventType.REPORT_VERIFIED,
        ReportVerifiedPayload(
            version=report.version, dropped_count=len(dropped), certainty_state=decision.state
        ),
        round=round,
    )
