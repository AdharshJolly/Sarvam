"""Which sources can carry a conclusion (CL-32). Pure rules and lists, no LLM.

Search engines rank keyword-stuffed vendor blogs and market-report teasers above regulators and
newspapers. These lists and rules let the pipeline (1) recognise reputable publishers, (2) search
them directly, (3) keep seats for them, and (4) refuse to call a point "well supported" when nobody
but blogs and vendors says so. The lists are starters: an unlisted site is tier 3, never dropped.
"""

from __future__ import annotations

import re

from backend.intel.place import REGIONS, Place

WORLD_NEWS = (
    "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk", "ft.com", "economist.com", "wsj.com",
    "nytimes.com", "washingtonpost.com", "theguardian.com", "bloomberg.com", "cnbc.com", "npr.org",
    "forbes.com", "fortune.com", "theverge.com", "wired.com", "arstechnica.com", "techcrunch.com",
    "restofworld.org", "qz.com", "axios.com", "aljazeera.com", "dw.com", "nikkei.com",
    "huffpost.com", "electrive.com", "theconversation.com", "hbr.org",
)  # fmt: skip
INDIA_NEWS = (
    "thehindu.com", "thehindubusinessline.com", "indianexpress.com", "newindianexpress.com",
    "deccanherald.com", "hindustantimes.com", "timesofindia.indiatimes.com", "timesofindia.com",
    "livemint.com",
    "economictimes.indiatimes.com", "business-standard.com", "financialexpress.com",
    "moneycontrol.com", "cnbctv18.com", "ndtv.com", "ndtvprofit.com", "forbesindia.com",
    "businesstoday.in", "outlookbusiness.com", "fortuneindia.com", "thehansindia.com",
    "telegraphindia.com", "tribuneindia.com", "theprint.in", "thewire.in", "scroll.in",
    "thenewsminute.com", "citizenmatters.in", "downtoearth.org.in", "the-ken.com", "thecore.in",
    "inc42.com", "yourstory.com", "entrackr.com", "medianama.com", "autocarpro.in",
    "swarajyamag.com", "ptinews.com", "aninews.in", "indiatoday.in",
)  # fmt: skip
INSTITUTES = (
    "theicct.org", "wri.org", "wri-india.org", "ceew.in", "cstep.in", "orfonline.org", "rmi.org",
    "rmi-india.org", "teriin.org", "cseindia.org", "iea.org", "irena.org", "worldbank.org",
    "ifc.org", "adb.org", "oecd.org", "imf.org", "un.org", "undp.org", "unep.org", "who.int",
    "weforum.org", "itf-oecd.org", "changing-transport.org", "giz.de", "siam.in", "crisil.com",
    "icra.in", "careratings.com", "ibef.org", "nasscom.in", "pewresearch.org", "brookings.edu",
    "rand.org", "datareportal.com", "ourworldindata.org",
)  # fmt: skip
ACADEMIC_SUFFIXES = (".edu", ".ac.in", ".ac.uk", ".edu.in", ".edu.au", ".ac.jp")

# Report shops, business-plan templates and the like: many names, one pattern.
_MILL = re.compile(
    r"(market|mark|data|econ|industry)[a-z]*(research|reports?|intelo|insights?|statsville)"
    r"|report(cubes|linker|ocean|sinsights)|researchnester|marqstats|businessplan|"
    r"financialmodel|bplan"
)
_NOT_A_BRAND = frozenset(
    """
    should what which when where does will would could company companies electric rental rentals
    scooter scooters india indian online market report news mobility energy green auto fleet battery
    policy commercial monthly subscription urban government state city official business startup
    startups charging vehicle vehicles rent rents ride rides rider riders bike bikes electric
    theft average monthly customers users many most some several
    data national public service services price pricing cost
    global micro smart home health finance digital daily best
    """.split()
)
_CAPITALISED = re.compile(r"\b[A-Z][A-Za-z0-9]{3,}")


def host_in(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def brand_of(host: str) -> str:
    """The label a company registers: `rent.yulu.bike` -> `yulu`, `acme.co.in` -> `acme`."""
    labels = host.lower().removeprefix("www.").split(".")
    brand = labels[-2] if len(labels) > 1 else labels[0]
    if brand in ("co", "com", "org", "net", "gen", "firm") and len(labels) > 2:
        brand = labels[-3]
    return brand.replace("-", "")


def is_reputable(host: str) -> bool:
    """Newsrooms, research institutes and universities (tier 2)."""
    return host_in(host, WORLD_NEWS + INDIA_NEWS + INSTITUTES) or host.endswith(ACADEMIC_SUFFIXES)


def is_mill(host: str) -> bool:
    return not is_reputable(host) and _MILL.search(brand_of(host)) is not None


def names_company(host: str, text: str) -> bool:
    """Does `text` name the company this site belongs to? Only capitalised words count, so
    "startup failure" does not make startup-movers.com a company the research asked about."""
    places = {*REGIONS, *(w for v in REGIONS.values() for w in v)}
    words = {w.lower() for w in _CAPITALISED.findall(text)} - _NOT_A_BRAND - places
    return _brand_matches(host, words)


def searched_company(host: str, context: str) -> bool:
    """Is this the site of a company the question or the search query names? Any case counts, since
    search queries are often lowercase."""
    places = {*REGIONS, *(w for v in REGIONS.values() for w in v)}
    words = {w for w in re.findall(r"[a-z0-9]{4,}", context.lower())} - _NOT_A_BRAND - places
    return _brand_matches(host, words)


def _brand_matches(host: str, words: set[str]) -> bool:
    """A word names a brand when the brand starts with it and it is a good part of the brand
    ("bounce" names bounceinfinity; "trans" does not name transportationhistory)."""
    brand = brand_of(host)
    return any(brand.startswith(w) and len(w) >= 0.4 * len(brand) for w in words)


def carries_weight(source_type: str, tier: int, domain: str, claim_text: str) -> bool:
    """Can this source, by itself, lend authority to this claim?

    A company's own page does so only for statements about that company: its price list proves its
    prices, its blog does not prove market demand.
    """
    if tier > 2:
        return False
    return source_type != "company_primary" or names_company(domain, claim_text)


def trusted_domains(place: Place) -> tuple[str, ...]:
    """Where a trusted-only search looks: official sites, newspapers and institutes."""
    if "india" in place.terms:
        return ("*.gov.in", "*.nic.in", *INDIA_NEWS[:16], *INSTITUTES[:7], "reuters.com")
    return ("*.gov", "*.gov.uk", "europa.eu", *WORLD_NEWS[:14], *INSTITUTES[:1], *INSTITUTES[10:20])


def search_country(place: Place) -> str | None:
    return "india" if "india" in place.terms else None
