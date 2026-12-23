"""Sources that give different end dates for the same scheme (CL-37). Deterministic, no LLM.

Numeric conflicts compare amounts, so "ended on 31 July 2026" and "continues until 31 March 2028"
passed as agreement. This finds them. It never picks a winner: the reader sees every date, who gives
it and which source is newest.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from backend.pipeline.dates import dates_in
from backend.store import repo
from contracts.models import Claim

_ENDS = re.compile(
    r"\b(until|till|through|up to|end(s|ed|ing)?|expir\w+|valid|extended|terminal date|clos\w+"
    r"|deadline)\b[^.;]{0,30}$",
    re.I,
)
# A named scheme: "E-DRIVE" / "E-Drive", "FAME". Units and currencies are not schemes.
_NAME = re.compile(r"\b(?:[A-Z]\w*-[A-Z]\w*|[A-Z]{3,})\b")
_NOT_NAMES = {"inr", "usd", "gst", "ceo", "kwh"}
_KIND = re.compile(r"\b(two|three|four)[- ]?wheeler", re.I)


@dataclass(frozen=True)
class DateDispute:
    subject: str
    dates: tuple[tuple[datetime, tuple[str, ...]], ...]  # end date -> claim ids, earliest first
    newest: str | None  # the claim whose source is newest, None when no source is dated
    newest_vouches: bool = True  # False: that source is a blog or vendor page

    @property
    def claim_ids(self) -> set[str]:
        return {cid for _, ids in self.dates for cid in ids}

    def sentence(self) -> str:
        parts = [f"{day(d)} {' '.join(f'[{i}]' for i in ids)}" for d, ids in self.dates]
        newest = next((d for d, ids in self.dates if self.newest in ids), None)
        tail = f" The newest source says {day(newest)} [{self.newest}]" if newest else ""
        if newest:
            tail += "." if self.newest_vouches else ", but it is not an official or news source."
        return (
            f"Sources give different end dates for {self.subject}: {' or '.join(parts)}.{tail}"
            " Confirm with the official notice."
        )


def day(d: datetime) -> str:
    return f"{d.day} {d:%B %Y}"


def end_date(text: str) -> datetime | None:
    """The date the text gives as an end, if it gives exactly one."""
    found = {when for start, when in dates_in(text) if _ENDS.search(text[:start])}
    return found.pop() if len(found) == 1 else None


def find_disputes(
    claims: Iterable[Claim],
    published: dict[str, datetime],
    weak: frozenset[str] | set[str] = frozenset(),
) -> list[DateDispute]:
    """`weak`: claims whose source cannot vouch for them. A page states its own date, so a weak page
    may call itself the newest; the sentence then says what kind of page it is."""
    groups: dict[tuple[str, str], dict[datetime, list[str]]] = {}
    label: dict[str, str] = {}
    for c in claims:
        when = end_date(c.text)
        if when is None:
            continue
        kind = _KIND.search(c.text)
        for name in dict.fromkeys(_NAME.findall(c.text)):
            if name.lower() in _NOT_NAMES:
                continue
            label.setdefault(name.lower(), name)
            key = (name.lower(), kind[1].lower() if kind else "")
            groups.setdefault(key, {}).setdefault(when, []).append(c.id)
    out: list[DateDispute] = []
    for (name, _), by_date in groups.items():
        if len(by_date) < 2:
            continue
        dated = [i for ids in by_date.values() for i in ids if i in published]
        newest = max(dated, key=lambda i: published[i]) if dated else None
        dispute = DateDispute(
            label[name],
            tuple((d, tuple(by_date[d])) for d in sorted(by_date)),
            newest,
            newest not in weak,
        )
        if all(dispute.claim_ids != other.claim_ids for other in out):
            out.append(dispute)
    return out


def _utc(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=UTC)  # PDF dates can lack a time zone


def published_dates(conn: sqlite3.Connection, claims: Iterable[Claim]) -> dict[str, datetime]:
    out: dict[str, datetime] = {}
    for c in claims:
        psg = repo.get_passage(conn, c.passage_id)
        src = repo.get_source(conn, psg.source_id) if psg else None
        if not src or not src.published_at:
            continue
        when = _utc(src.published_at)
        if src.retrieved_at and when > _utc(src.retrieved_at) + timedelta(days=1):
            continue  # a page cannot have been published after it was read
        out[c.id] = when
    return out
