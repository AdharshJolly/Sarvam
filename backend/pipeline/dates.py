"""When was a page published? (CL-36) Deterministic, no LLM.

Decisions depend on what is current, so a wrong date is worse than none. A page's own metadata wins;
a date printed near the top of the text comes next; a guess from the page's markup is used only when
it is not suspiciously close to the day the page was read (an "updated today" clock).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

# Pages are untrusted: every repeat is bounded, and a tag is found first and read second, so a page
# built to make the search slow cannot (time grows in step with page size).
_META = re.compile(r'"datePublished"\s{0,20}:\s{0,20}"([^"]{1,100})"|(<meta\b[^>]{0,2000}>)')
_CONTENT = re.compile(r'content="([^"]{1,100})"')


def _stamps(html: str) -> Iterator[str]:
    for m in _META.finditer(html):
        if m[1]:
            yield m[1]
        elif "article:published_time" in m[2] or "datePublished" in m[2]:
            content = _CONTENT.search(m[2])
            if content:
                yield content[1]


_MONTHS = {
    m: i + 1
    for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())
}  # fmt: skip
_M = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_IN_TEXT = re.compile(
    rf"\b(?:{_M}\s+(\d{{1,2}}),?\s+(20\d\d)|(\d{{1,2}})\s+{_M},?\s+(20\d\d)|(20\d\d)-(\d\d)-(\d\d))\b",
    re.I | re.A,  # ASCII only: otherwise "\u017fep" matches "sep" and is no known month
)
_BEFORE = re.compile(r"(published|updated|posted|story is from)[^\n]{0,15}$", re.I)
_AFTER = re.compile(r"^,?\s*(\|\s*)?\d{1,2}[:.]\d\d")  # "Aug 05, 2026 17:36 IST"
TOP_OF_PAGE = 600
JUST_NOW = timedelta(days=3)


def _make(year: str, month: int, day: str) -> datetime | None:
    try:
        return datetime(int(year), month, int(day), tzinfo=UTC)
    except ValueError:
        return None


def _is_dateline(text: str, m: re.Match) -> bool:
    """Is this the page's own date, not one the article talks about? It is labelled, carries a
    time, or stands alone on a line near the top."""
    before, after = text[max(0, m.start() - 40) : m.start()], text[m.end() : m.end() + 15]
    if _BEFORE.search(before) or _AFTER.search(after):
        return True
    alone = before.endswith("\n") and (after.startswith("\n") or not after)
    return alone and m.start() < TOP_OF_PAGE


def dates_in(text: str) -> Iterator[tuple[int, datetime]]:
    """Every full date (with a day) in the text: where it starts, and the date."""
    for m in _IN_TEXT.finditer(text):
        found = _read(m)
        if found:
            yield m.start(), found


def _read(m: re.Match) -> datetime | None:
    g = m.groups()
    if g[0]:
        return _make(g[2], _MONTHS[g[0].lower()], g[1])
    if g[3]:
        return _make(g[5], _MONTHS[g[4].lower()], g[3])
    return _make(g[6], int(g[7]), g[8])


def date_in_text(text: str, *, now: datetime, dateline: bool = True) -> datetime | None:
    """The first full date (with a day) that is not in the future; by default only a dateline."""
    for m in _IN_TEXT.finditer(text):
        if dateline and not _is_dateline(text, m):
            continue
        found = _read(m)
        if found and found <= now + timedelta(days=1):
            return found
    return None


def published_date(
    html: str, text: str, guess: datetime | None, *, now: datetime
) -> datetime | None:
    for stamp in _stamps(html):
        found = date_in_text(stamp.replace("T", " "), now=now, dateline=False)
        if found:
            return found
    if guess is not None and now - guess > JUST_NOW:
        return guess
    # Never the guess itself here: a page that really is days old usually says so in its text.
    return date_in_text(text, now=now)


_HEDGES = (
    (r"\b(would|could|might|may) have\b",
     r"\b(would|could|might|may|expect\w*|project\w*|estimat\w*|predict\w*)\b"),
    (r"\b(in some cases|(in )?some cities|in certain cases|as high as|as low as|as much as)\b",
     r"\b(some|certain|as high as|as low as|as much as|up to|can|maximum|between|report\w*)\b"),
    (r"\b(plans? to|planned|expected to|projected|proposes?|proposed|draft|aims? to|poised to)\b",
     r"\b(plan\w*|expect\w*|project\w*|propos\w*|draft|aim\w*|target\w*|poised|will|intend\w*|predict\w*"
     r"|estimat\w*|by 20\d\d|requir\w*|would|set to|permit\w*)\b"),
    (r"\b(assum\w+|hypothetical\w*|illustrative)\b",
     r"\b(assum\w+|hypothetical\w*|illustrative|estimat\w*)\b"),
)  # fmt: skip


def lost_hedge(claim_text: str, quote: str) -> str | None:
    """The hedge the quote carries and the claim dropped (would have opted -> opted), or None."""
    for in_quote, in_text in _HEDGES:
        m = re.search(in_quote, quote, re.I)
        if m and not re.search(in_text, claim_text, re.I):
            return m.group(0)
    return None
