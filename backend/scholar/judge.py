"""How far the studies behind a point can be trusted (CL-41). Code only, no model.

Studies are counted, not papers and not sentences: papers reporting one registered trial, or the
same group working on the same data, are one study. What a study is worth follows from how it was
done, how many people or cases it covered, whether others found the same, and whether its full text
was read. The journal's name and the number of citations are never used.

The approach follows the idea of GRADE (start from the design, then mark down or up with reasons),
simplified to what can be decided from stored facts. It is a guide, not a GRADE rating.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter
from dataclasses import dataclass, field

from backend.intel.coverage import CellResult
from backend.intel.origins import OriginResult, jaccard, shingles
from backend.scholar.identify import family, fold, title_words
from backend.store import papers as shelf_store
from backend.store import repo
from backend.store.papers import StoredPaper
from contracts.models import (
    CoverageState,
    EvidenceStrength,
    OriginMethod,
    Paper,
    PaperVersion,
    ReadDepth,
    Retraction,
    Stance,
    Strength,
    StudyDesign,
    Verdict,
)

_START = {
    StudyDesign.SYSTEMATIC_REVIEW: 4,
    StudyDesign.RANDOMISED_TRIAL: 4,
    StudyDesign.EXPERIMENT: 3,
    StudyDesign.BENCHMARK: 3,
    StudyDesign.COHORT: 2,
    StudyDesign.CASE_CONTROL: 2,
    StudyDesign.CROSS_SECTIONAL: 2,
    StudyDesign.MODELLING: 2,
    StudyDesign.QUALITATIVE: 2,
    StudyDesign.THEORETICAL: 2,
    StudyDesign.CASE_REPORT: 1,
    StudyDesign.NARRATIVE_REVIEW: 1,
    StudyDesign.OPINION: 1,
    StudyDesign.UNKNOWN: 1,
}
_LEVEL = {4: Strength.HIGH, 3: Strength.MODERATE, 2: Strength.LOW, 1: Strength.VERY_LOW}
OBSERVED = {StudyDesign.COHORT, StudyDesign.CASE_CONTROL, StudyDesign.CROSS_SECTIONAL}
# Designs whose weight depends on how many people or cases were studied.
COUNTED = OBSERVED | {StudyDesign.RANDOMISED_TRIAL, StudyDesign.EXPERIMENT}
SMALL_SAMPLE = 100
SAME_TEXT = 0.6
_TRIAL_ID = re.compile(r"\b(NCT\d{8}|ISRCTN\d{8}|CTRI/\d{4}/\d{2,3}/\d{6}|ACTRN\d{14}"
                       r"|DRKS\d{8}|ChiCTR[\w-]*\d{8,})\b")  # fmt: skip


def design_label(design: StudyDesign) -> str:
    if design is StudyDesign.UNKNOWN:
        return "study of unknown design"
    hyphen = design in (StudyDesign.CROSS_SECTIONAL, StudyDesign.CASE_CONTROL)
    return design.value.replace("_", "-" if hyphen else " ")


# ---------------------------------------------------------------- one study, several papers


def _people(paper: Paper) -> set[str]:
    return {family(a) + "|" + fold(a.partition(",")[2]).strip()[:1] for a in paper.authors}


def share_authors(a: Paper, b: Paper) -> bool:
    """At least two people in common, making up half of the shorter author list."""
    pa, pb = _people(a), _people(b)
    both = len(pa & pb)
    return both >= 2 and both >= 0.5 * min(len(pa), len(pb))


def _same_title(a: str, b: str) -> bool:
    """One title is the other, give or take a subtitle. Reviews appear in two places this way."""
    short, long = sorted((title_words(a), title_words(b)), key=len)
    return len(short) >= 6 and long[: len(short)] == short


def _data_key(paper: Paper) -> str | None:
    named = paper.card.data_source if paper.card else None
    return " ".join(re.findall(r"\w+", fold(named.value))) or None if named else None


@dataclass
class _Seen:
    sp: StoredPaper
    trials: set[str]
    text: set


def study_clusters(conn: sqlite3.Connection, run_id: str) -> list[OriginResult]:
    """One origin per study among the papers that were read, in source order."""
    by_source = shelf_store.by_source(conn, run_id)
    seen: list[_Seen] = []
    for source in repo.list_sources(conn, run_id, status="fetched"):
        sp = by_source.get(source.id)
        if sp is None:
            continue
        passages = repo.list_passages(conn, source.id)
        own = " ".join(p.text for p in passages if p.section in ("abstract", "methods", "funding"))
        # A review names every trial it covers; that does not make it one of them.
        review = sp.paper.design in (StudyDesign.SYSTEMATIC_REVIEW, StudyDesign.NARRATIVE_REVIEW)
        trials = set() if review else set(_TRIAL_ID.findall(f"{sp.abstract} {own}"))
        abstract = sp.abstract or " ".join(p.text for p in passages if p.section == "abstract")
        seen.append(_Seen(sp, trials, shingles(abstract, 5)))
    parent = list(range(len(seen)))
    why: dict[int, tuple[OriginMethod, str]] = {}

    def root(i: int) -> int:
        while parent[i] != i:
            i = parent[i]
        return i

    for i, a in enumerate(seen):
        for j in range(i):
            b = seen[j]
            link = _linked(a, b)
            if link and root(i) != root(j):
                old, keep = max(root(i), root(j)), min(root(i), root(j))
                parent[old] = keep
                why[keep] = why.get(keep) or link
                why.pop(old, None)
    groups: dict[int, list[_Seen]] = {}
    for i, s in enumerate(seen):
        groups.setdefault(root(i), []).append(s)
    out = []
    for r, members in groups.items():
        method, note = why.get(r, (OriginMethod.NONE, ""))
        label = short_name(members[0].sp.paper) + (f" ({note})" if note else "")
        ids = [m.sp.paper.source_id for m in members if m.sp.paper.source_id]
        out.append(OriginResult(label=label, method=method, source_ids=ids))
    return out


def _linked(a: _Seen, b: _Seen) -> tuple[OriginMethod, str] | None:
    pa, pb = a.sp.paper, b.sp.paper
    if common := a.trials & b.trials:
        return OriginMethod.SHARED_NUMBER, f"same registered trial {sorted(common)[0]}"
    if a.text and b.text and jaccard(a.text, b.text) >= SAME_TEXT:
        return OriginMethod.NEAR_DUPLICATE, "same abstract"
    if share_authors(pa, pb) and _same_title(pa.title, pb.title):
        return OriginMethod.NEAR_DUPLICATE, "same study published twice"
    if share_authors(pa, pb) and (key := _data_key(pa)) and key == _data_key(pb):
        return OriginMethod.ATTRIBUTION, "same authors and data"
    return None


# ---------------------------------------------------------------- names


def short_name(paper: Paper) -> str:
    """`Smith et al. 2020`, the way studies are named in a review."""
    names = [a.split(",")[0].strip() for a in paper.authors if a.strip()]
    year = str(paper.year) if paper.year else "n.d."
    if not names:
        words = paper.title.split()
        return f"{' '.join(words[:5])}{'...' if len(words) > 5 else ''} {year}"
    if len(names) == 1:
        who = names[0]
    elif len(names) == 2:
        who = f"{names[0]} and {names[1]}"
    else:
        who = f"{names[0]} et al."
    return f"{who} {year}"


# ---------------------------------------------------------------- strength of one point


@dataclass
class Study:
    """One study's evidence on one point, whatever number of papers reports it."""

    papers: list[Paper] = field(default_factory=list)
    stances: list[Stance | None] = field(default_factory=list)
    claim_ids: list[str] = field(default_factory=list)
    firm: bool = False  # at least one claim its passage fully supports

    @property
    def lead(self) -> Paper:
        return max(self.papers, key=lambda p: _START[p.design])

    @property
    def full_text(self) -> bool:
        return any(p.read_depth is ReadDepth.FULL_TEXT for p in self.papers)

    @property
    def sample(self) -> int | None:
        return max((p.card.sample_size for p in self.papers if p.card and p.card.sample_size),
                   default=None)  # fmt: skip

    @property
    def stance(self) -> Stance | None:
        said = Counter(s for s in self.stances if s is not None)
        if not said:
            return None
        if len(said) == 1:
            return next(iter(said))
        (first, n), (_, m) = said.most_common(2)
        return first if n >= 2 * m and first is not Stance.MIXED else Stance.MIXED


def studies_by_slot(conn: sqlite3.Connection, run_id: str) -> dict[str, list[Study]]:
    """What counts as evidence: a study's own result, kept by the verifier, from a paper that has
    neither been retracted nor is under an expression of concern."""
    by_source = shelf_store.by_source(conn, run_id)
    origin_of = {
        sid: o.id for o in repo.list_origins(conn, run_id) for sid in o.member_source_ids
    }  # fmt: skip
    verdicts = repo.latest_verdicts(conn, run_id)
    protocol = shelf_store.get_protocol(conn, run_id)
    tested = protocol.propositions if protocol else {}
    found: dict[str, dict[str, Study]] = {}
    for c in repo.list_claims(conn, run_id, include_rejected=False):
        link, passage = verdicts.get(c.id), repo.get_passage(conn, c.passage_id)
        sp = by_source.get(passage.source_id) if passage else None
        if link is None or sp is None or c.secondhand:
            continue
        if link.verdict not in (Verdict.SUPPORTS, Verdict.PARTIAL):
            continue
        if sp.paper.retraction in (Retraction.RETRACTED, Retraction.CONCERN):
            continue
        if c.stance is None and tested.get(c.slot_id):
            continue  # it says nothing about the statement, for example "this was not measured"
        key = origin_of.get(passage.source_id, passage.source_id)
        study = found.setdefault(c.slot_id, {}).setdefault(key, Study())
        if sp.paper.id not in {p.id for p in study.papers}:
            study.papers.append(sp.paper)
        study.stances.append(c.stance)
        study.claim_ids.append(c.id)
        study.firm = study.firm or link.verdict is Verdict.SUPPORTS
    return {slot: list(s.values()) for slot, s in found.items()}


def _count(n: int, word: str) -> str:
    irregular = {
        "study": "studies",
        "study of unknown design": "studies of unknown design",
        "cross-sectional": "cross-sectional studies",
        "case-control": "case-control studies",
        "cohort": "cohort studies",
        "modelling": "modelling studies",
        "qualitative": "qualitative studies",
        "theoretical": "theoretical papers",
        "opinion": "opinion papers",
    }
    if n != 1:
        return f"{n} {irregular.get(word, word[:-1] + 'ies' if word.endswith('y') else word + 's')}"
    one = irregular.get(word, "")
    return f"1 {one.replace('studies', 'study').replace('papers', 'paper') or word}"


_WEAKER = re.compile(
    r"non-?\s?randomi[sz]ed|observational|before[- ]and[- ]after|interrupted time"
    r"|quasi-?\s?experiment|cohort|cross-?\s?sectional",
    re.I,
)


def _covers_trials(review: Paper) -> bool:
    """A review is worth what the studies in it are worth: its own words must name trials, and
    must not say that weaker designs were let in beside them."""
    card = review.card
    said = [f.value for f in (card.aim, card.sample, card.method, card.result) if f] if card else []
    said += [f.quote for f in (card.aim, card.sample, card.method) if f] if card else []
    text = " ".join([review.title, *said])
    if _WEAKER.search(text):
        return False
    return bool(re.search(r"\brandomi[sz]ed|\bRCTs?\b", text, re.I))


def rate(slot_id: str, studies: list[Study]) -> EvidenceStrength:
    """The strength of one point with the reasons a reader can check."""
    n = len(studies)
    if not n:
        return EvidenceStrength(
            slot_id=slot_id, strength=Strength.NONE, reasons=["No study with a usable result."]
        )
    stance = Counter(s.stance for s in studies)
    ways = {
        "studies_for": stance[Stance.FOR],
        "studies_against": stance[Stance.AGAINST],
        "studies_no_effect": stance[Stance.NO_EFFECT],
        "studies_mixed": stance[Stance.MIXED],
    }
    designs = Counter(s.lead.design for s in studies)
    best = max(designs, key=lambda d: _START[d])
    level = _START[best]
    mix = ", ".join(_count(k, design_label(d)) for d, k in designs.most_common())
    reasons = [f"{_count(n, 'study')}: {mix}."]
    reviews = designs[StudyDesign.SYSTEMATIC_REVIEW]
    if (
        reviews
        and not designs[StudyDesign.RANDOMISED_TRIAL]
        and not any(
            _covers_trials(s.lead)
            for s in studies
            if s.lead.design is StudyDesign.SYSTEMATIC_REVIEW
        )
    ):
        level = 3
        reasons.append("Started at moderate: it is not clear that the review covers trials.")
    if reviews and n > 1:
        reasons.append("A review may already include some of the other studies.")
    if n == 1 and not reviews:
        level -= 1
        reasons.append("Marked down: only one study.")
    strong = [s for s in studies if _START[s.lead.design] == _START[best]]
    if _START[best] >= 3 and len(strong) == 1 and n > 1 and not reviews:
        level -= 1
        reasons.append(f"Marked down: only one of them is a {design_label(best)}.")
    if not any(s.full_text for s in studies):
        level = min(level - 1, 2)
        reasons.append("Marked down: only abstracts could be read.")
    elif level > 3 and 2 * sum(s.full_text for s in studies) < n:
        level = 3
        reasons.append("Held at moderate: most of the studies could be read only as abstracts.")
    if disputed(ways):
        level -= 1
        reasons.append(f"Marked down: the studies disagree ({directions(ways)}).")
    if not reviews:
        counted = [s for s in studies if s.lead.design in COUNTED]
        sizes = [s.sample for s in counted]
        if counted and all(sizes) and sum(x or 0 for x in sizes) < SMALL_SAMPLE:
            level -= 1
            reasons.append(f"Marked down: only {sum(x or 0 for x in sizes)} participants in all.")
        elif counted and not any(sizes) and best in COUNTED:
            reasons.append("No sample size was found in the text.")
    if all(s.lead.version is PaperVersion.PREPRINT for s in studies):
        level -= 1
        reasons.append("Marked down: preprints only, not peer reviewed.")
    if not any(s.firm for s in studies):
        level -= 1
        reasons.append("Marked down: the results only partly match this point.")
    same_way = max(ways["studies_for"], ways["studies_against"], ways["studies_no_effect"])
    if best in OBSERVED and same_way >= 4 and same_way == n:
        level += 1
        reasons.append(f"Marked up: {same_way} independent studies point the same way.")
    if n > 1 and (pairs := _shared_authors(studies)):
        reasons.append(f"{pairs} of the {n} studies share authors with another one.")
    return EvidenceStrength(
        slot_id=slot_id, strength=_LEVEL[max(1, min(4, level))], reasons=reasons, studies=n, **ways
    )


def _shared_authors(studies: list[Study]) -> int:
    return sum(
        any(share_authors(s.lead, other.lead) for other in studies if other is not s)
        for s in studies
    )


def disputed(ways: dict[str, int]) -> bool:
    """A real disagreement: at least a quarter of the studies that tested it point another
    way. A mixed result agrees by half."""
    sides = [ways["studies_for"], ways["studies_against"], ways["studies_no_effect"]]
    mixed = ways.get("studies_mixed", 0)
    total = sum(sides) + mixed
    apart = total - max(sides) - 0.5 * mixed
    return total >= 2 and apart >= max(1, 0.25 * total)


def directions(ways: dict[str, int]) -> str:
    words = (
        ("studies_for", "supports it", "support it"),
        ("studies_against", "contradicts it", "contradict it"),
        ("studies_no_effect", "finds no effect", "find no effect"),
        ("studies_mixed", "is mixed", "are mixed"),
    )
    return ", ".join(
        f"{ways[k]} {one if ways[k] == 1 else many}" for k, one, many in words if ways[k]
    )


def assess(conn: sqlite3.Connection, run_id: str) -> list[EvidenceStrength]:
    found = studies_by_slot(conn, run_id)
    return [rate(s.id, found.get(s.id, [])) for s in repo.list_slots(conn, run_id)]


def cells(conn: sqlite3.Connection, run_id: str) -> list[CellResult]:
    """The coverage matrix of an academic run: GREEN needs moderate or high strength, at least two
    studies or a systematic review, and no disagreement left standing."""
    found = studies_by_slot(conn, run_id)
    out = []
    for slot in repo.list_slots(conn, run_id):
        studies = found.get(slot.id, [])
        s = rate(slot.id, studies)
        claims = sum(len(x.claim_ids) for x in studies)
        ways = s.model_dump()
        enough = s.studies >= slot.min_independent or any(
            x.lead.design is StudyDesign.SYSTEMATIC_REVIEW for x in studies
        )
        split = disputed(ways)
        if not studies:
            state, reason = CoverageState.RED, "No study with a usable result was found."
        elif split:
            state = CoverageState.AMBER
            reason = f"The studies disagree: {directions(ways)}."
        elif enough and s.strength in (Strength.HIGH, Strength.MODERATE):
            state = CoverageState.GREEN
            reason = f"{_count(s.studies, 'study')}, {s.strength.value} strength."
        else:
            state = CoverageState.AMBER
            reason = f"{_count(s.studies, 'study')}, {s.strength.value.replace('_', ' ')} strength."
            reason += "".join(f" {r}" for r in s.reasons if r.startswith("Marked down"))
        out.append(
            CellResult(
                slot_id=slot.id,
                state=state,
                independent_origins=s.studies,
                supporting_claims=claims,
                open_conflicts=0,
                reason=reason,
            )
        )
    return out
