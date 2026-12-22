"""Discover and qualify (FR-04, FR-05, 9.2, task T04). Queries and qualification are code.

Two differently phrased queries per task go through the gateway; hits are canonicalised,
de-duplicated per run, classified by rule (type and authority tier) and stored as `found` sources.
"""

from __future__ import annotations

import asyncio
import re
import sqlite3
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.gateway import BudgetExceeded, CallMetrics, GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.search import SearchHit
from backend.intel.place import Place, place_of
from backend.pipeline import trust
from backend.store import repo
from backend.store.emit import Emitter
from contracts.config import Settings
from contracts.events import (
    EventType,
    PhaseEnteredPayload,
    SourceFoundPayload,
    TaskStartedPayload,
)
from contracts.models import EvidenceSlot, FailureType, Phase, Scope, SourceType, Task, TaskKind

TRACKING_PARAMS = {"gclid", "fbclid", "ref", "mc_cid", "mc_eid"}
DEFAULT_PORTS = {"http": 80, "https": 443}
STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how", "in", "is", "it",
    "of", "on", "or", "that", "the", "to", "what", "which", "with",
}  # fmt: skip

REGULATOR_HOSTS = {"rbi.org.in"}
REGULATOR_SUFFIXES = (".gov.in", ".nic.in", ".gov")
# Peer-reviewed publisher and index hosts (tier 1). Checked before the regulator rule because
# PubMed and PMC live under nih.gov. doi.org is deliberately absent: anyone can register a DOI and
# point it anywhere, so a redirect host cannot vouch for the page it lands on.
SCHOLARLY_DOMAINS = (
    "pubmed.ncbi.nlm.nih.gov", "pmc.ncbi.nlm.nih.gov", "europepmc.org", "nature.com",
    "sciencedirect.com", "link.springer.com", "springeropen.com", "onlinelibrary.wiley.com",
    "tandfonline.com", "journals.sagepub.com", "jstor.org", "ieeexplore.ieee.org", "dl.acm.org",
    "journals.plos.org", "frontiersin.org", "mdpi.com", "cell.com", "science.org", "pnas.org",
    "bmj.com", "thelancet.com", "nejm.org", "aclanthology.org", "proceedings.mlr.press",
)  # fmt: skip
# Preprint and open-submission hosts (tier 2): scholarly in kind, but not peer reviewed.
PREPRINT_DOMAINS = (
    "arxiv.org", "biorxiv.org", "medrxiv.org", "ssrn.com", "openreview.net", "openalex.org",
    "semanticscholar.org",
)  # fmt: skip
COMPANY_PATH_WORDS = ("pricing", "plans", "about", "press", "newsroom", "investor")
NEWS_DOMAINS = (
    "economictimes.indiatimes.com", "livemint.com", "business-standard.com", "thehindu.com",
    "thehindubusinessline.com", "hindustantimes.com", "moneycontrol.com", "financialexpress.com",
    "ndtv.com", "timesofindia.indiatimes.com", "reuters.com", "bloomberg.com", "techcrunch.com",
    "inc42.com", "yourstory.com", "entrackr.com", "medianama.com",
)  # fmt: skip
REPORT_DOMAINS = (
    "mckinsey.com", "bcg.com", "statista.com", "ibef.org", "redseer.com", "nasscom.in",
    "gartner.com", "deloitte.com", "pwc.in", "kpmg.com",
)  # fmt: skip
BLOG_DOMAINS = (
    "blogspot.com", "medium.com", "substack.com", "wordpress.com", "reddit.com", "quora.com",
)  # fmt: skip
# CL-27 (v2 only). Video and social pages rarely hold citable text.
SOCIAL_DOMAINS = (
    "youtube.com", "facebook.com", "instagram.com", "x.com", "twitter.com", "tiktok.com",
    "pinterest.com",
)  # fmt: skip
# Research institutes and international bodies: read as reports (tier 2).
INSTITUTE_DOMAINS = (
    "theicct.org", "wri-india.org", "wri.org", "cstep.in", "orfonline.org", "ceew.in", "rmi.org",
    "iea.org", "worldbank.org", "adb.org", "oecd.org", "undp.org",
)  # fmt: skip
# More market-report teaser shops, ranked last like AGGREGATOR_DOMAINS.
REPORT_MILLS = (
    "factmr.com", "persistencemarketresearch.com", "skyquestt.com", "indexbox.io",
    "gminsights.com", "databridgemarketresearch.com", "marketreportsworld.com",
    "verifiedmarketreports.com", "globenewswire.com", "openpr.com", "leadiq.com",
)  # fmt: skip

# Secondary sources: paywalled market-research teasers, company-data directories and
# encyclopedias. They restate numbers from elsewhere, so they rank last within their tier (CL-19).
AGGREGATOR_DOMAINS = (
    "grandviewresearch.com", "mordorintelligence.com", "researchandmarkets.com",
    "straitsresearch.com", "fortunebusinessinsights.com", "marqstats.com", "marketsandmarkets.com",
    "alliedmarketresearch.com", "precedenceresearch.com", "imarcgroup.com", "6wresearch.com",
    "expertmarketresearch.com", "kenresearch.com", "techsciresearch.com", "giiresearch.com",
    "marketresearchfuture.com", "transparencymarketresearch.com", "verifiedmarketresearch.com",
    "tracxn.com", "cbinsights.com", "crunchbase.com", "zoominfo.com", "pitchbook.com",
    "linkedin.com", "wikipedia.org",
)  # fmt: skip


def canonicalize_url(url: str) -> str:
    """Lowercase scheme and host, drop default port, fragment and tracking params, sort the rest."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower().removeprefix("www.")
    netloc = host
    if parts.port and parts.port != DEFAULT_PORTS.get(scheme):
        netloc = f"{host}:{parts.port}"
    query = sorted(
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    )
    path = parts.path.rstrip("/") if parts.path != "/" else "/"
    return urlunsplit((scheme, netloc, path, urlencode(query), ""))


def _host_in(host: str, domains: tuple[str, ...] | set[str]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def classify(
    url: str, context: str | None = None, *, trusted: bool = False
) -> tuple[SourceType, int, str]:
    """(source_type, authority_tier, domain) by rule, no LLM. Lists are starters.

    With `context` (v2, CL-27: the question and the search query) a `/pricing` or `/about` path is
    a company's own page only when its domain names a company the research is asking about; any
    site can have an "about" page. `trusted` (CL-32) uses the longer lists in `trust.py`, and a
    company must be named by a real name, not by a generic word of the question.
    """
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().removeprefix("www.")
    path = parts.path.lower()
    if _host_in(host, SCHOLARLY_DOMAINS):
        return SourceType.SCHOLARLY, 1, host
    if _host_in(host, PREPRINT_DOMAINS):
        return SourceType.SCHOLARLY, 2, host
    is_gov = "gov" in host.split(".")  # ftc.gov, gov.uk, sebi.gov.in, x.gov.au
    if _host_in(host, REGULATOR_HOSTS) or host.endswith(REGULATOR_SUFFIXES) or is_gov:
        return SourceType.REGULATOR, 1, host
    if trusted and trust.is_reputable(host):
        return SourceType.NEWS, 2, host
    if _host_in(host, NEWS_DOMAINS) or _host_in(host, REPORT_DOMAINS):
        return SourceType.NEWS, 2, host
    if _host_in(host, BLOG_DOMAINS) or "forum" in path:
        return SourceType.BLOG, 3, host
    if context is not None:
        if _host_in(host, INSTITUTE_DOMAINS):
            return SourceType.NEWS, 2, host
        if _host_in(host, SOCIAL_DOMAINS):
            return SourceType.BLOG, 3, host
        if trusted and (trust.is_mill(host) or is_aggregator(url) or _host_in(host, REPORT_MILLS)):
            return SourceType.UNKNOWN, 3, host
        if (trust.searched_company if trusted else _is_named_company)(host, context):
            return SourceType.COMPANY_PRIMARY, 1, host
        return SourceType.UNKNOWN, 3, host
    if any(word in re.split(r"[/\-_.]", path) for word in COMPANY_PATH_WORDS):
        return SourceType.COMPANY_PRIMARY, 1, host
    return SourceType.UNKNOWN, 3, host


_GENERIC_BRANDS = {
    "electric", "rental", "rentals", "scooter", "scooters", "india", "online", "market", "report",
    "news", "mobility", "energy", "green", "auto", "fleet", "battery",
}  # fmt: skip


def _is_named_company(host: str, context: str) -> bool:
    """The domain's brand label contains a distinctive word of the context ("yulu" -> yulu.bike)."""
    labels = host.split(".")
    brand = labels[-2] if len(labels) > 1 else labels[0]
    if brand in ("co", "com", "org", "net") and len(labels) > 2:
        brand = labels[-3]
    words = {w for w in _tokens(context) if len(w) >= 4} - _GENERIC_BRANDS
    return any(brand == w or brand.startswith(w) for w in words)


def pinned_sources(urls: list[str]) -> list[tuple[str, str]]:
    """(url, canonical url) for the pages a user added, duplicates dropped, in the given order.

    Raises ValueError naming the first URL that is not an absolute http(s) URL with a host.
    """
    out: dict[str, str] = {}
    for raw in urls:
        url = raw.strip()
        parts = urlsplit(url)
        if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
            raise ValueError(f"not a web address: {url[:200]!r}")
        out.setdefault(canonicalize_url(url), url)
    return [(url, canonical) for canonical, url in out.items()]


def is_aggregator(url: str) -> bool:
    """A secondary source that restates other sources' numbers (ranked last within its tier)."""
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    return _host_in(host, AGGREGATOR_DOMAINS)


def relevance(hit: SearchHit, query: str) -> float:
    """Share of the query's content words found in the hit's title, snippet and URL (0 to 1)."""
    want = set(_tokens(query))
    if not want:
        return 0.0
    have = set(_tokens(f"{hit.title} {hit.snippet} {hit.url} {(hit.cleaned_text or '')[:2000]}"))
    return len(want & have) / len(want)


def _tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP_WORDS]


def second_query(
    task_query: str, slot_name: str, scope: Scope, place_names: tuple[str, ...] = ()
) -> str:
    """A differently phrased query: slot name, then the keywords reversed, then the place.

    `place_names` (CL-23) is the question's place; without it the scope's geography or time
    horizon is used.
    """
    base = _tokens(task_query)
    slot = _tokens(slot_name)
    place = _tokens(" ".join(place_names) or scope.geography or scope.time_horizon or "")
    rest = [w for w in reversed(base) if w not in slot and w not in place]
    tokens = list(dict.fromkeys([*slot, *rest, *place]))
    if set(tokens) == set(base):  # never the same query after normalisation
        tokens.append("latest")
    return " ".join(tokens)


def queries_for(
    task: Task,
    slot: EvidenceSlot | None,
    scope: Scope,
    count: int,
    place_names: tuple[str, ...] = (),
    v2: bool = False,
) -> list[str]:
    """The searches for one task.

    v2 (CL-27): the planner's two differently aimed queries in round 0, one query per follow-up task
    (so the search budget reaches twice as many gaps), never a reordering of the first query.
    """
    out = [task.query_text]
    if v2:
        if count > 1 and task.round == 0:
            head = " ".join(task.query_text.split()[:6])
            out.append(task.alt_query or f"{head} official report data")
        return out[:count]
    if count > 1:
        out.append(second_query(task.query_text, slot.name if slot else "", scope, place_names))
    return out[:count]


@dataclass
class _Found:
    hit: SearchHit
    metrics: CallMetrics
    query: str = ""


async def run_discover(
    gateway: ToolGateway,
    conn: sqlite3.Connection,
    em: Emitter,
    settings: Settings,
    run_id: str,
    scope: Scope,
    *,
    round: int = 0,
    reason: str = "Searching for sources for every evidence slot.",
) -> int:
    """DISCOVER phase for the pending tasks of `round`. Returns the number of new sources stored.

    A failed search blocks only its own task. BudgetExceeded is re-raised after every task that
    could finish has been persisted, so the controller can take the wrap-up path. When every
    search of the round failed (a provider or network outage), a BLOCKED GatewayError is raised
    the same way, except in round 0 when the user added pages that can still be read.
    """
    t = settings.thresholds
    em.emit(
        EventType.PHASE_ENTERED,
        PhaseEnteredPayload(phase=Phase.DISCOVER, reason=reason),
        round=round,
    )
    any_pinned = False
    if round == 0:  # pages the user added were stored when the run was created (CL-20)
        for source in repo.list_sources(conn, run_id):
            if source.task_id is None:
                any_pinned = True
                em.emit(EventType.SOURCE_FOUND, SourceFoundPayload(source=source), round=round)
    slots = {s.id: s for s in repo.list_slots(conn, run_id)}
    tasks = repo.list_tasks(conn, run_id, status="pending", round=round)
    run = repo.get_run(conn, run_id)
    place = place_of(run.question if run else "", scope)
    place_names = place.names if t.focused_queries else ()
    budget_error: BudgetExceeded | None = None
    stored = 0

    def started(task: Task) -> None:
        slot = slots.get(task.slot_id)
        em.emit(
            EventType.TASK_STARTED,
            TaskStartedPayload(
                task_id=task.id,
                slot_id=task.slot_id,
                query_text=task.query_text,
                kind=task.kind,
                reason=f"Searching for: {slot.name if slot else task.slot_id}.",
            ),
            round=round,
        )

    weak_slots = {
        c.slot_id
        for c in (repo.list_coverage(conn, run_id, round=round - 1) if round else [])
        if c.independent_origins > 0
    }
    country = trust.search_country(place)
    domains = trust.trusted_domains(place)

    async def trusted_search(task: Task, index: int, query: str):
        """CL-32: one search of a pair (and the follow-up of a slot that has only thin evidence)
        looks at official sites, newspapers and institutes only; the other searches the open web.
        If the provider refuses the site list, the same words go to the open web instead."""
        wide = {"max_results": t.trusted_results_per_query, "country": country}
        only = index == 1 or (task.kind is TaskKind.GAP and task.slot_id in weak_slots)
        if only:
            try:
                return await gateway.search(query, include_domains=domains, **wide)
            except BudgetExceeded:
                raise
            except GatewayError:
                pass
        return await gateway.search(query, **wide)

    async def search(task: Task) -> list:
        queries = queries_for(
            task, slots.get(task.slot_id), scope, t.queries_per_task, place_names, t.quality_v2
        )
        calls = (
            [trusted_search(task, i, q) for i, q in enumerate(queries)]
            if t.trusted_sources
            else [gateway.search(q, max_results=t.results_per_query) for q in queries]
        )
        return await asyncio.gather(*calls, return_exceptions=True)

    def persist(task: Task, results: list) -> None:
        nonlocal budget_error, stored
        found: list[_Found] = []
        errors: list[GatewayError] = []
        queries = queries_for(
            task, slots.get(task.slot_id), scope, t.queries_per_task, place_names, t.quality_v2
        )
        for query, res in zip(queries, results, strict=True):
            if isinstance(res, BudgetExceeded):
                budget_error = budget_error or res
            elif isinstance(res, GatewayError):
                errors.append(res)
            elif isinstance(res, BaseException):
                raise res
            else:
                found.extend(_Found(h, res.metrics, query) for h in res.value)
        if not found and (errors or budget_error):
            repo.set_task_status(conn, run_id, task.id, "blocked")
            err = errors[0] if errors else budget_error
            em.emit(
                EventType.TASK_STARTED,
                TaskStartedPayload(
                    task_id=task.id,
                    slot_id=task.slot_id,
                    query_text=task.query_text,
                    kind=task.kind,
                    reason=f"Task blocked ({err.failure.value}): {err.message or 'search failed'}.",
                ),
                round=round,
            )
            return
        stored += _store_sources(
            conn,
            em,
            settings,
            run_id,
            task,
            found,
            round,
            place if t.rank_by_place else None,
            run.question if run and t.quality_v2 else None,
        )
        repo.set_task_status(conn, run_id, task.id, "done")

    # Searches run concurrently, but everything stored or emitted happens in task order after they
    # all finish: source ids, duplicate ownership and event order never depend on which provider
    # call answered first, so a replay (which answers instantly) reproduces a live run (FR-26).
    for task in tasks:
        started(task)
    outcomes = await asyncio.gather(*(search(task) for task in tasks))
    for task, results in zip(tasks, outcomes, strict=True):
        persist(task, results)
    if budget_error is not None:
        raise budget_error
    outage = _total_outage(outcomes)
    if outage is not None and not (round == 0 and any_pinned):
        # No search answered at all: the run cannot learn anything new, so it must not be
        # reported as researched-but-insufficient. The controller wraps up as BLOCKED.
        raise GatewayError(
            FailureType.BLOCKED,
            f"every search in round {round} failed: {outage.message or outage.failure.value}",
        )
    return stored


def _total_outage(outcomes: list[list]) -> GatewayError | None:
    """The first BLOCKED error when the round searched and not one query succeeded, else None.

    An empty result list is an answer (nothing found), not an outage.
    """
    results = [res for task_results in outcomes for res in task_results]
    if not results or any(not isinstance(res, BaseException) for res in results):
        return None
    return next(
        (r for r in results if isinstance(r, GatewayError) and r.failure is FailureType.BLOCKED),
        None,
    )


def _rank_v2(candidates: list[tuple], local) -> list[tuple]:
    """v2 order (CL-27): topical match first (in three bands), then place, authority and provider
    order; report mills and social pages last; one page per site before any site's second page."""

    def key(c: tuple) -> tuple:
        url, item = c[2], c[5]
        host = c[4]
        weak = is_aggregator(url) or _host_in(host, REPORT_MILLS) or _host_in(host, SOCIAL_DOMAINS)
        score = relevance(item.hit, item.query)
        band = 0 if score >= 0.6 else 1 if score >= 0.35 else 2
        return (weak, band, not local(c), c[0], -score)

    ordered = sorted(candidates, key=key)
    first: list[tuple] = []
    repeat: list[tuple] = []
    seen: set[str] = set()
    for c in ordered:
        (repeat if c[4] in seen else first).append(c)
        seen.add(c[4])
    return first + repeat


MAX_WEAK_PAGES_PER_SITE = 2


def _rank_trusted(
    candidates: list[tuple], place: Place | None, stored: dict[str, int], seats: int = 4
) -> list[tuple]:
    """CL-32 order: relevance, authority and place add up, so a relevant newspaper or government
    page beats a slightly better-matching vendor blog, and an off-topic one does not. Report mills
    and social pages go last. One site supplies one page per task while others are available, and an
    unknown site at most two pages per run (`stored` counts what the run already has). When
    reputable pages would fill every seat, the last one goes to a closely matching open-web page:
    prices and terms are often stated only by the companies themselves."""

    def match_of(c: tuple) -> float:
        hit = c[5].hit  # title and snippet only: any long page shares words with any query
        return relevance(SearchHit(hit.url, hit.title, hit.snippet), c[5].query)

    def is_weak(c: tuple) -> bool:
        return (
            is_aggregator(c[2])
            or _host_in(c[4], REPORT_MILLS)
            or _host_in(c[4], SOCIAL_DOMAINS)
            or trust.is_mill(c[4])
        )

    def score(c: tuple) -> float:
        tier, _, url, _, _, item = c
        match = match_of(c)
        near = place.closeness(url, f"{item.hit.title} {item.hit.snippet}") if place else 0.0
        return (
            match
            + (0.35 if tier <= 2 else 0.0)
            + 0.25 * near
            - (0.5 if match < 0.35 else 0.0)
            - (1.0 if is_weak(c) else 0.0)
        )

    first: list[tuple] = []
    repeat: list[tuple] = []
    seen = dict(stored)
    here: set[str] = set()
    for c in sorted(candidates, key=lambda c: (-score(c), c[0])):
        host = c[4]
        if c[0] > 2 and seen.get(host, 0) >= MAX_WEAK_PAGES_PER_SITE:
            continue
        (repeat if host in here else first).append(c)
        here.add(host)
        seen[host] = seen.get(host, 0) + 1
    ranked = first + repeat
    if len(ranked) > seats > 1 and all(c[0] <= 2 for c in ranked[:seats]):
        i = next(
            (
                i
                for i, c in enumerate(ranked)
                if i >= seats and c[0] > 2 and not is_weak(c) and match_of(c) >= 0.6
            ),
            None,
        )
        if i is not None:
            ranked.insert(seats - 1, ranked.pop(i))
    return ranked


def _store_sources(
    conn: sqlite3.Connection,
    em: Emitter,
    settings: Settings,
    run_id: str,
    task: Task,
    found: list[_Found],
    round: int,
    place: Place | None = None,
    question: str | None = None,  # set for v2 ranking (CL-27)
) -> int:
    v2 = question is not None
    candidates: list[tuple[int, str, str, SourceType, str, _Found]] = []
    seen: set[str] = set()
    for item in found:
        if urlsplit(item.hit.url).scheme.lower() not in ("http", "https"):
            continue
        canonical = canonicalize_url(item.hit.url)
        if canonical in seen or repo.source_exists(conn, run_id, canonical):
            continue  # duplicates are dropped (per run)
        seen.add(canonical)
        stype, tier, domain = classify(
            item.hit.url,
            f"{question} {item.query}" if v2 else None,
            trusted=settings.thresholds.trusted_sources,
        )
        candidates.append((tier, canonical, item.hit.url, stype, domain, item))
    # Stable: hits about the question's place first (CL-23, when `place` is given), then
    # authority tier, aggregators last within a tier, then provider order.
    demote = settings.thresholds.demote_aggregators

    def local(c: tuple) -> bool:
        hit = c[5].hit
        return place is not None and place.is_local(hit.url, f"{hit.title} {hit.snippet}")

    if v2 and settings.thresholds.trusted_sources:
        stored: dict[str, int] = {}
        for s in repo.list_sources(conn, run_id):
            stored[s.domain] = stored.get(s.domain, 0) + 1
        candidates = _rank_trusted(candidates, place, stored, settings.thresholds.sources_per_task)
        candidates = candidates[: settings.thresholds.sources_per_task]
    elif v2:
        candidates = _rank_v2(candidates, local)[: settings.thresholds.sources_per_task]
    else:
        candidates.sort(key=lambda c: (not local(c), c[0], demote and is_aggregator(c[2])))
        candidates = candidates[: settings.thresholds.sources_per_task]
    count = 0
    for tier, canonical, url, stype, domain, item in candidates:
        source = repo.insert_source(
            conn,
            run_id,
            url=url,
            canonical_url=canonical,
            domain=domain,
            publisher=domain,
            source_type=stype.value,
            authority_tier=tier,
            task_id=task.id,
        )
        if item.hit.cleaned_text:
            folder = settings.artifact_dir / run_id
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{source.id}.provider.txt").write_text(
                item.hit.cleaned_text, encoding="utf-8", newline="\n"
            )
        em.emit(
            EventType.SOURCE_FOUND,
            SourceFoundPayload(source=source),
            round=round,
            metrics=item.metrics,
        )
        count += 1
    return count
