"""Which records are the same paper, and what is known about it once they are merged (CL-41).

One study often appears as a preprint, a journal article and an index entry without an identifier.
Counting those separately would make one result look like three, so records are merged before
anything is judged. Pure and deterministic.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field, replace

from backend.gateway.scholar import PaperRecord, clean_arxiv, clean_doi

MIN_TITLE_WORDS = 4  # "Editorial" and "Introduction" are not identities
YEARS_APART = 3  # a preprint can take this long to appear in a journal

_VERSION_RANK = {"published": 0, "other": 1, "preprint": 2}
_NOTICE_RANK = {"retraction": 0, "concern": 1, "correction": 2, None: 3}


def fold(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text)
    return "".join(c for c in norm if not unicodedata.combining(c)).lower()


def title_words(title: str) -> list[str]:
    return re.findall(r"\w+", fold(title))


def family(author: str) -> str:
    return " ".join(re.findall(r"\w+", fold(author.split(",")[0])))


def _title_key(r: PaperRecord) -> str | None:
    words = title_words(r.title)
    return "".join(words) if len(words) >= MIN_TITLE_WORDS else None


def _ids(r: PaperRecord) -> list[str]:
    pairs = (("doi", r.doi), ("arxiv", r.arxiv_id), ("pmid", r.pmid), ("oa", r.openalex_id))
    return [f"{k}:{v}" for k, v in pairs if v]


def _same_by_title(a: PaperRecord, b: PaperRecord) -> bool:
    """Same title, and nothing that says otherwise: the first author and the years must fit."""
    if a.authors and b.authors and family(a.authors[0]) != family(b.authors[0]):
        return False
    if not (a.authors and b.authors) and a.year != b.year:
        return False
    return not (a.year and b.year and abs(a.year - b.year) > YEARS_APART)


def merge(a: PaperRecord, b: PaperRecord) -> PaperRecord:
    """One record from two: the published version describes the paper, both supply their routes,
    and the more serious notice always wins."""
    first, second = sorted((a, b), key=lambda r: _VERSION_RANK.get(r.version, 1))
    worse = min((a, b), key=lambda r: _NOTICE_RANK[r.notice])
    blanks = {
        name: getattr(second, name)
        for name in ("year", "date", "venue", "volume", "issue", "pages", "doi", "arxiv_id",
                     "pmid", "pmcid", "openalex_id")
        if not getattr(first, name)
    }  # fmt: skip
    if first.version == "published" and second.version == "preprint":
        for name in ("volume", "issue", "pages", "venue", "date"):
            blanks.pop(name, None)  # those describe the preprint, not the article
    return replace(
        first,
        **blanks,
        authors=first.authors or second.authors,
        cited_by=max((c for c in (a.cited_by, b.cited_by) if c is not None), default=None),
        abstract=max(first.abstract, second.abstract, key=len),
        work_type="review" if "review" in (a.work_type, b.work_type) else first.work_type,
        notice=worse.notice,
        notice_detail=worse.notice_detail,
        checked=a.checked or b.checked,
        routes=list(dict.fromkeys([*first.routes, *second.routes])),
        refs=list(dict.fromkeys([*first.refs, *second.refs])),
    )


@dataclass
class Library:
    """The distinct papers found so far. `add` returns the position and whether it is new."""

    records: list[PaperRecord] = field(default_factory=list)
    _by_id: dict[str, int] = field(default_factory=dict)
    _by_title: dict[str, list[int]] = field(default_factory=dict)

    def find(self, r: PaperRecord) -> int | None:
        for key in _ids(r):
            if key in self._by_id:
                return self._by_id[key]
        for i in self._by_title.get(_title_key(r) or "", []):
            if _same_by_title(self.records[i], r):
                return i
        return None

    def add(self, r: PaperRecord) -> tuple[int, bool]:
        at = self.find(r)
        new = at is None
        if at is None:
            at = len(self.records)
            self.records.append(r)
        else:
            self.records[at] = merge(self.records[at], r)
        for key in _ids(r) + _ids(self.records[at]):
            self._by_id.setdefault(key, at)
        for rec in (r, self.records[at]):
            key = _title_key(rec)
            if key and at not in self._by_title.setdefault(key, []):
                self._by_title[key].append(at)
        return at, new


def identifier_in(url: str) -> tuple[str, str] | None:
    """("doi" | "arxiv", id) named by a link a person added, or None."""
    text = url.strip()
    if "arxiv.org/" in text.lower() and (arxiv := clean_arxiv(text.split("?")[0].split("#")[0])):
        return "arxiv", arxiv
    m = re.search(r"10\.\d{4,9}/[^\s?#]+", text)
    if m:
        raw = re.sub(r"(/(full|abstract|pdf|epdf|html|fulltext)|\.pdf)+/?$", "", m[0], flags=re.I)
        if doi := clean_doi(raw):
            arxiv = clean_arxiv(doi.removeprefix("10.48550/arxiv."))
            return ("arxiv", arxiv) if doi.startswith("10.48550/") and arxiv else ("doi", doi)
    return None
