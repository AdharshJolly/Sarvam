"""Scholarly indexes (CL-41): OpenAlex, Europe PMC, arXiv and Crossref behind one shape.

Each index answers with `PaperRecord`s, so the pipeline never sees a provider's own format. Only the
gateway calls this module. Certificate checks are never relaxed, and no request carries anything
about the person asking: the services that invite an email address work without one.
"""

from __future__ import annotations

import asyncio
import html
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import quote

import httpx
from lxml import etree

from backend.gateway import GatewayError, http_failure
from backend.gateway.search import _abstract_from_index
from contracts.config import Settings
from contracts.models import FailureType

# Smallest gap between two requests to one service, from its published limits.
MIN_GAP_SECONDS = {"openalex": 0.12, "crossref": 0.25, "europepmc": 0.15, "arxiv": 3.0,
                   "openalex_meaning": 1.1}  # fmt: skip
MEANING_REFUSALS = 2
MEANING_SECONDS = 12.0
_PARTICLES = {"van", "von", "de", "der", "den", "del", "della", "di", "da", "dos", "du", "la", "le",
              "bin", "ibn", "al", "el", "ter", "ten"}  # fmt: skip
_SUFFIXES = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv"}
_OPENALEX_FIELDS = (
    "id,doi,ids,display_name,authorships,publication_year,publication_date,primary_location,"
    "best_oa_location,locations,type,cited_by_count,is_retracted,abstract_inverted_index,"
    "referenced_works,biblio"
)
_PREPRINT_DOI = re.compile(r"^10\.(48550|1101|21203|2139|31234|31219|26434|20944|36227)/")


@dataclass(frozen=True)
class PaperRecord:
    provider: str
    title: str
    url: str
    authors: list[str] = field(default_factory=list)  # "Family, Given"
    year: int | None = None
    date: str | None = None  # ISO date of publication, when the index gives a full one
    venue: str | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    pmid: str | None = None
    pmcid: str | None = None
    openalex_id: str | None = None
    work_type: str = "article"
    version: str = "other"  # published | preprint | other
    cited_by: int | None = None
    abstract: str = ""
    notice: str | None = None  # retraction | concern | correction; None = none known
    notice_detail: str = ""
    checked: bool = False  # the index keeps retraction notices, so no notice means none known
    routes: list[str] = field(default_factory=list)  # addresses of the text, best first
    refs: list[str] = field(default_factory=list)  # OpenAlex ids of the works it cites


class ScholarIndex(Protocol):
    async def call(
        self,
        provider: str,
        op: str,
        value: str,
        *,
        limit: int = 25,
        years: tuple[int | None, int | None] = (None, None),
    ) -> list[PaperRecord]:
        """op: keyword | meaning | doi | ids | citing. An unknown identifier gives []."""
        ...


# ---------------------------------------------------------------- identifiers and names


def clean_doi(raw: str | None) -> str | None:
    if not raw:
        return None
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", raw.strip(), flags=re.I).lower()
    doi = doi.rstrip(".,;")
    return doi if re.match(r"^10\.\d{4,9}/\S+$", doi) else None


def clean_arxiv(raw: str | None) -> str | None:
    if not raw:
        return None
    m = re.search(
        r"(?:arxiv\.org/(?:abs|pdf|html)/|arxiv[.:]\s*)?"
        r"(\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z]{2})?/\d{7})(?:v\d+)?(?:\.pdf)?$",
        raw.strip(),
        flags=re.I,
    )
    return m[1].lower() if m else None


def family_first(name: str) -> str:
    """`Jane Q. van Dijk` -> `van Dijk, Jane Q.`; a name that already has a comma is kept."""
    name = " ".join(name.split())
    if "," in name or " " not in name:
        return name
    words = name.split(" ")
    tail = [words.pop()] if words[-1].lower() in _SUFFIXES and len(words) > 2 else []
    cut = len(words) - 1
    while cut > 1 and words[cut - 1].lower() in _PARTICLES:
        cut -= 1
    return f"{' '.join(words[cut:])}, {' '.join(words[:cut] + tail)}"


def plain(text: str | None) -> str:
    """Index text without markup: titles and abstracts arrive with HTML or JATS tags in them."""
    if not text:
        return ""
    text = re.sub(r"<(?:/?(?:p|title|sec|h\d|br)|jats:)[^<>]*>", " ", text, flags=re.I)
    return " ".join(html.unescape(re.sub(r"</?[a-zA-Z][^<>]*>", "", text)).split())


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- one parser per index


def parse_openalex(work: dict[str, Any]) -> PaperRecord | None:
    title = plain(work.get("display_name"))
    if not title or work.get("type") in ("paratext", "retraction", "erratum"):
        return None
    ids = work.get("ids") or {}
    primary = work.get("primary_location") or {}
    source = primary.get("source") or {}
    best = work.get("best_oa_location") or {}
    places = [p for p in [best, primary, *(work.get("locations") or [])] if p]
    doi = clean_doi(work.get("doi"))
    arxiv = next(
        (
            a
            for p in places
            for u in (p.get("landing_page_url"), p.get("pdf_url"))
            if u and "arxiv.org" in u and (a := clean_arxiv(u))
        ),
        None,
    )
    if arxiv is None and doi and doi.startswith("10.48550/arxiv."):
        arxiv = clean_arxiv(doi.removeprefix("10.48550/arxiv."))
    open_places = [p for p in places if p.get("is_oa")]
    routes = [p["pdf_url"] for p in open_places if p.get("pdf_url")]
    routes += [p["landing_page_url"] for p in open_places if p.get("landing_page_url")]
    kind = work.get("type") or "article"
    if kind == "preprint" or (doi and _PREPRINT_DOI.match(doi)):
        version = "preprint"
    elif source.get("type") in ("journal", "conference", "book series"):
        version = "published"
    elif source.get("type") == "repository" and primary.get("version") == "submittedVersion":
        version = "preprint"
    else:
        version = "other"
    biblio = work.get("biblio") or {}
    first, last = biblio.get("first_page"), biblio.get("last_page")
    openalex_id = (work.get("id") or "").rsplit("/", 1)[-1] or None
    return PaperRecord(
        provider="openalex",
        title=title,
        url=(f"https://doi.org/{doi}" if doi else None)
        or primary.get("landing_page_url")
        or f"https://openalex.org/{openalex_id}",
        authors=[
            family_first(a["author"]["display_name"])
            for a in work.get("authorships") or []
            if (a.get("author") or {}).get("display_name")
        ],
        year=_int(work.get("publication_year")),
        date=work.get("publication_date"),
        venue=source.get("display_name"),
        volume=biblio.get("volume"),
        issue=biblio.get("issue"),
        pages=f"{first}-{last}" if first and last and first != last else first,
        doi=doi,
        arxiv_id=arxiv,
        pmid=(ids.get("pmid") or "").rstrip("/").rsplit("/", 1)[-1] or None,
        pmcid=_pmcid(ids.get("pmcid")),
        openalex_id=openalex_id,
        work_type=kind,
        version=version,
        cited_by=_int(work.get("cited_by_count")),
        abstract=_abstract_from_index(work.get("abstract_inverted_index")),
        notice="retraction" if work.get("is_retracted") else None,
        notice_detail="Marked as retracted in OpenAlex." if work.get("is_retracted") else "",
        checked=work.get("is_retracted") is not None,
        routes=list(dict.fromkeys(routes)),
        refs=[r.rsplit("/", 1)[-1] for r in work.get("referenced_works") or []],
    )


def _pmcid(raw: str | None) -> str | None:
    m = re.search(r"(\d{4,})/?$", raw or "")
    return f"PMC{m[1]}" if m else None


def parse_europepmc(row: dict[str, Any]) -> PaperRecord | None:
    title = plain(row.get("title")).rstrip(".")
    if not title:
        return None
    journal = row.get("journalInfo") or {}
    kinds = [k.lower() for k in (row.get("pubTypeList") or {}).get("pubType") or []]
    corrections = (row.get("commentCorrectionList") or {}).get("commentCorrection") or []
    notes = {str(c.get("type", "")).lower() for c in corrections}
    notice, detail = None, ""
    if "retracted publication" in kinds or any(n.startswith("retraction in") for n in notes):
        notice, detail = "retraction", "Marked as retracted in Europe PMC."
    elif any(n.startswith("expression of concern in") for n in notes):
        notice, detail = "concern", "Expression of concern listed in Europe PMC."
    if any(k in ("retraction of publication", "published erratum") for k in kinds):
        return None  # the notice itself, not a study
    doi = clean_doi(row.get("doi"))
    pmcid = row.get("pmcid")
    preprint = row.get("source") == "PPR"
    routes = []
    if pmcid and row.get("isOpenAccess") == "Y":
        routes.append(full_text_xml(pmcid))
    for link in (row.get("fullTextUrlList") or {}).get("fullTextUrl") or []:
        if link.get("availabilityCode") in ("OA", "F") and link.get("documentStyle") == "pdf":
            routes.append(link["url"])
    authors = []
    for a in (row.get("authorList") or {}).get("author") or []:
        if a.get("lastName"):
            given = a.get("firstName") or a.get("initials") or ""
            authors.append(f"{a['lastName']}, {given}".rstrip(", "))
        elif a.get("collectiveName"):
            authors.append(a["collectiveName"])
    work_type = "article"
    if any("review" in k for k in kinds):
        work_type = "review"
    elif preprint:
        work_type = "preprint"
    return PaperRecord(
        provider="europepmc",
        title=title,
        url=f"https://doi.org/{doi}"
        if doi
        else f"https://europepmc.org/article/{row.get('source')}/{row.get('id')}",
        authors=authors,
        year=_int(row.get("pubYear")) or _int(journal.get("yearOfPublication")),
        date=row.get("firstPublicationDate"),
        venue=(journal.get("journal") or {}).get("title"),
        volume=journal.get("volume"),
        issue=journal.get("issue"),
        pages=row.get("pageInfo"),
        doi=doi,
        pmid=row.get("pmid"),
        pmcid=pmcid,
        work_type=work_type,
        version="preprint" if preprint else "published",
        cited_by=_int(row.get("citedByCount")),
        abstract=plain(row.get("abstractText")),
        notice=notice,
        notice_detail=detail,
        checked=row.get("source") == "MED",
        routes=routes,
    )


def full_text_xml(pmcid: str) -> str:
    return f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"


def archive_xml(pmcid: str) -> str:
    """The same article from the US archive's service for programs: open-access papers only."""
    return (
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
        f"?db=pmc&id={pmcid.removeprefix('PMC')}&retmode=xml"
    )


def safe_xml(body: bytes) -> etree._Element | None:
    """Untrusted XML without entities, external files or network access. None when unusable."""
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False, recover=True
    )
    try:
        return etree.fromstring(body, parser)
    except (etree.XMLSyntaxError, ValueError):
        return None


_ATOM = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}


def parse_arxiv(body: bytes) -> list[PaperRecord]:
    root = safe_xml(body)
    if root is None or not str(root.tag).endswith("feed"):
        raise ValueError("not an Atom feed")
    out = []
    for e in root.findall("a:entry", _ATOM):
        arxiv = clean_arxiv(e.findtext("a:id", "", _ATOM))
        title = plain(e.findtext("a:title", "", _ATOM))
        if not arxiv or not title:
            continue  # arXiv reports an error as an entry without an identifier
        date = e.findtext("a:published", "", _ATOM)[:10]
        venue = plain(e.findtext("x:journal_ref", "", _ATOM)) or "arXiv"
        abstract = plain(e.findtext("a:summary", "", _ATOM))
        comment = plain(e.findtext("x:comment", "", _ATOM))
        withdrawn = bool(re.search(r"\bwithdrawn\b", f"{comment} {abstract[:200]}", re.I))
        out.append(
            PaperRecord(
                provider="arxiv",
                title=title,
                url=f"https://arxiv.org/abs/{arxiv}",
                authors=[
                    family_first(n)
                    for a in e.findall("a:author", _ATOM)
                    if (n := plain(a.findtext("a:name", "", _ATOM)))
                ],
                year=_int(date[:4]),
                date=date or None,
                venue=venue,
                doi=clean_doi(e.findtext("x:doi", None, _ATOM)),
                arxiv_id=arxiv,
                work_type="preprint",
                version="preprint",
                abstract=abstract,
                notice="retraction" if withdrawn else None,
                notice_detail="Withdrawn by its authors on arXiv." if withdrawn else "",
                routes=[f"https://arxiv.org/pdf/{arxiv}"],
            )
        )
    return out


_NOTICES = {
    "retraction": "retraction",
    "withdrawal": "retraction",
    "removal": "retraction",
    "partial_retraction": "concern",
    "expression_of_concern": "concern",
    "correction": "correction",
    "corrigendum": "correction",
    "erratum": "correction",
}


def parse_crossref(message: dict[str, Any]) -> PaperRecord | None:
    title = plain((message.get("title") or [""])[0])
    doi = clean_doi(message.get("DOI"))
    if not title or not doi:
        return None
    worst, detail = None, ""
    for level in ("retraction", "concern", "correction"):
        hit = next(
            (
                u
                for u in message.get("updated-by") or []
                if _NOTICES.get(str(u.get("type", "")).lower()) == level
            ),
            None,
        )
        if hit:
            when = ((hit.get("updated") or {}).get("date-parts") or [[None]])[0][0]
            worst = level
            detail = f"{str(hit['type']).replace('_', ' ').capitalize()} notice" + (
                f" of {when}" if when else ""
            )
            detail += f" ({hit['DOI']}), listed in Crossref." if hit.get("DOI") else "."
            break
    parts = ((message.get("published") or {}).get("date-parts") or [[None]])[0]
    full = len(parts) == 3 and all(parts)
    kind = message.get("type") or "journal-article"
    preprint = kind == "posted-content"
    journal = kind in ("journal-article", "proceedings-article")
    return PaperRecord(
        provider="crossref",
        title=title,
        url=f"https://doi.org/{doi}",
        authors=[
            f"{a['family']}, {a.get('given', '')}".rstrip(", ") if a.get("family") else a["name"]
            for a in message.get("author") or []
            if a.get("family") or a.get("name")
        ],
        year=_int(parts[0]) if parts else None,
        date=f"{parts[0]:04d}-{parts[1]:02d}-{parts[2]:02d}" if full else None,
        venue=plain((message.get("container-title") or [""])[0]) or None,
        volume=message.get("volume"),
        issue=message.get("issue"),
        pages=message.get("page"),
        doi=doi,
        work_type="preprint" if preprint else "article" if journal else kind,
        version="preprint" if preprint else "published" if journal else "other",
        cited_by=_int(message.get("is-referenced-by-count")),
        abstract=plain(message.get("abstract")),
        notice=worst,
        notice_detail=detail,
        checked=True,
    )


# ---------------------------------------------------------------- the client


class ScholarHttp:
    """Live access to the four indexes, one request at a time per service."""

    def __init__(
        self,
        openalex_key: str = "",
        *,
        client: httpx.AsyncClient | None = None,
        timeout: float = 25.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._key = openalex_key
        self._client = client
        self._timeout = timeout
        self._sleep = sleep
        self._locks = {name: asyncio.Lock() for name in MIN_GAP_SECONDS}
        self._last: dict[str, float] = {}
        self._meaning_turn = asyncio.Lock()
        self._refused = 0  # searches by meaning in a row that OpenAlex turned away

    async def _get(self, provider: str, url: str, params: dict[str, str]) -> httpx.Response | None:
        """None for an identifier the service does not know (HTTP 404)."""
        async with self._locks[provider]:
            wait = self._last.get(provider, -1e9) + MIN_GAP_SECONDS[provider] - time.monotonic()
            if wait > 0:
                await self._sleep(wait)
            client = self._client or httpx.AsyncClient(timeout=self._timeout)
            try:
                resp = await client.get(
                    url,
                    params=params,
                    follow_redirects=True,
                    timeout=MEANING_SECONDS if provider == "openalex_meaning" else self._timeout,
                )
                if resp.status_code == 404:
                    return None
                resp.raise_for_status()
                return resp
            except httpx.HTTPError as exc:
                raise http_failure(provider, exc) from exc
            finally:
                self._last[provider] = time.monotonic()
                if self._client is None:
                    await client.aclose()

    async def call(
        self,
        provider: str,
        op: str,
        value: str,
        *,
        limit: int = 25,
        years: tuple[int | None, int | None] = (None, None),
    ) -> list[PaperRecord]:
        try:
            handler = getattr(self, f"_{provider}")
            return await handler(op, value, limit, years)
        except GatewayError:
            raise
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            raise GatewayError(
                FailureType.STEP_FAILED, f"{provider} returned an unparseable response"
            ) from exc

    async def _by_meaning(self, url: str, params: dict[str, str]) -> httpx.Response | None:
        """Slow and tightly limited at OpenAlex: it queues on its own, so keyword searches never
        wait for it, and after two refusals in a row it is left alone for the rest of the run."""
        async with self._meaning_turn:
            if self._refused >= MEANING_REFUSALS:
                raise GatewayError(FailureType.STEP_FAILED, "openalex is refusing this search")
            try:
                resp = await self._get("openalex_meaning", url, params)
            except GatewayError:
                self._refused += 1
                raise
            self._refused = 0
            return resp

    async def _openalex(self, op, value, limit, years) -> list[PaperRecord]:
        base = "https://api.openalex.org/works"
        params = {"select": _OPENALEX_FIELDS}
        if self._key:
            params["api_key"] = self._key
        if op == "doi":
            resp = await self._get("openalex", f"{base}/doi:{quote(value, safe='/')}", params)
            record = parse_openalex(resp.json()) if resp is not None else None
            return [record] if record else []
        filters = []
        lo, hi = years
        if op in ("keyword", "meaning") and (lo or hi):
            filters.append(f"publication_year:{lo or ''}-{hi or ''}")
        if op == "keyword":
            params["search"] = value
        elif op == "meaning":
            params["search.semantic"] = value[:1500]
        elif op == "ids":
            filters.append(f"openalex:{value}")
        elif op == "citing":
            filters.append(f"cites:{value}")
            params["sort"] = "cited_by_count:desc"
        else:
            raise ValueError(op)
        if filters:
            params["filter"] = ",".join(filters)
        params["per_page"] = str(min(limit, 100))
        if op == "meaning":
            resp = await self._by_meaning(base, params)
        else:
            resp = await self._get("openalex", base, params)
        rows = resp.json()["results"] if resp is not None else []
        return [r for w in rows if (r := parse_openalex(w))]

    async def _europepmc(self, op, value, limit, years) -> list[PaperRecord]:
        lo, hi = years
        query = f'DOI:"{value}"' if op == "doi" else f"({value})"
        if op == "keyword" and (lo or hi):
            query += f" AND PUB_YEAR:[{lo or 1800} TO {hi or 2100}]"
        params = {
            "query": query,
            "format": "json",
            "resultType": "core",
            "pageSize": str(min(limit, 100)),
        }
        url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
        resp = await self._get("europepmc", url, params)
        rows = resp.json()["resultList"]["result"] if resp is not None else []
        return [r for w in rows if (r := parse_europepmc(w))]

    async def _arxiv(self, op, value, limit, years) -> list[PaperRecord]:
        params = {"max_results": str(min(limit, 100))}
        if op == "ids":
            params["id_list"] = value
        else:
            words = re.findall(r"[\w-]+", value)
            query = " AND ".join(f"all:{w}" for w in words)
            lo, hi = years
            if lo or hi:
                query += f" AND submittedDate:[{lo or 1991}01010000 TO {hi or 2100}12312359]"
            params |= {"search_query": query, "sortBy": "relevance"}
        resp = await self._get("arxiv", "https://export.arxiv.org/api/query", params)
        return parse_arxiv(resp.content) if resp is not None else []

    async def _crossref(self, op, value, limit, years) -> list[PaperRecord]:
        if op != "doi":
            raise ValueError(op)
        url = f"https://api.crossref.org/works/{quote(value, safe='')}"
        resp = await self._get("crossref", url, {})
        record = parse_crossref(resp.json()["message"]) if resp is not None else None
        return [record] if record else []


def scholar_from_settings(settings: Settings) -> ScholarHttp:
    return ScholarHttp(settings.openalex_api_key.get_secret_value())
