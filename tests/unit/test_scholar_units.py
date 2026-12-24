"""The parts of an academic run on their own (CL-41): index parsers, identity, text, reading checks,
strength of evidence, references and files."""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from dataclasses import replace

import httpx
import pytest
from lxml import etree

from backend.gateway import GatewayError
from backend.gateway.scholar import (
    PaperRecord,
    ScholarHttp,
    clean_arxiv,
    clean_doi,
    parse_arxiv,
    parse_crossref,
    parse_europepmc,
    parse_openalex,
)
from backend.scholar.export import bibtex, cite_keys, docx, ris
from backend.scholar.identify import Library, identifier_in
from backend.scholar.judge import Study, disputed, rate, share_authors
from backend.scholar.read import checked_card, checked_design, is_secondhand, sample_size
from backend.scholar.text import (
    from_jats,
    from_plain,
    heading_kind,
    is_full_text,
    is_this_paper,
    passages_of,
)
from backend.scholar.write import reference, study_labels
from contracts.config import Thresholds
from contracts.llm import CardFieldDraft, StudyCardDraft
from contracts.models import (
    CardField,
    Paper,
    PaperVersion,
    Passage,
    ReadDepth,
    Retraction,
    Stance,
    StudyCard,
    StudyDesign,
)


def rec(title="Sleep and the start of the school day", **kw) -> PaperRecord:
    base = {"provider": "openalex", "title": title, "url": "https://x.example/1"}
    return PaperRecord(**{**base, "authors": ["Alvarez, Ana"], "year": 2020, **kw})


def paper(pid="W1", **kw) -> Paper:
    base = dict(id=pid, run_id="R", title="Sleep and school", url="https://x.example", year=2020,
                authors=["Alvarez, Ana", "Brandt, Bo", "Chen, Cy"], found_by="search",
                read_depth="full_text", version="published")  # fmt: skip
    return Paper(**{**base, **kw})


# ---------------------------------------------------------------- identifiers and parsers


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("https://doi.org/10.1000/ABC.1", "10.1000/abc.1"),
        ("doi:10.1000/abc", "10.1000/abc"),
        ("not a doi", None),
        (None, None),
    ],
)
def test_clean_doi(raw, want):
    assert clean_doi(raw) == want


def test_clean_arxiv_drops_the_version():
    assert clean_arxiv("http://arxiv.org/abs/2101.00001v3") == "2101.00001"
    assert clean_arxiv("https://arxiv.org/pdf/2101.00001v2.pdf") == "2101.00001"


@pytest.mark.parametrize(
    ("url", "want"),
    [
        ("https://doi.org/10.1000/xyz.1", ("doi", "10.1000/xyz.1")),
        ("https://www.nature.org/doi/full/10.1000/xyz.1", ("doi", "10.1000/xyz.1")),
        ("https://arxiv.org/abs/2101.00001v2", ("arxiv", "2101.00001")),
        ("https://doi.org/10.48550/arXiv.2101.00001", ("arxiv", "2101.00001")),
        ("https://example.org/blog", None),
    ],
)
def test_identifier_in_a_link(url, want):
    assert identifier_in(url) == want


def test_openalex_record_with_almost_everything_missing():
    r = parse_openalex({"id": "https://openalex.org/W1", "display_name": "T", "doi": None})
    assert r is not None and r.url == "https://openalex.org/W1" and r.authors == []
    assert not r.checked  # nothing was said about a retraction, so nothing is claimed
    assert parse_openalex({"id": "W2", "display_name": None}) is None


def test_openalex_retraction_and_routes():
    r = parse_openalex(
        {
            "id": "https://openalex.org/W1",
            "display_name": "T <i>x</i>",
            "is_retracted": True,
            "authorships": [{"author": {"display_name": "Ludwig van Beethoven"}}, {"author": None}],
            "primary_location": {"source": None, "is_oa": False, "pdf_url": "https://paywall/x"},
            "best_oa_location": {"is_oa": True, "pdf_url": "https://oa/x.pdf"},
            "locations": None,
        }
    )
    assert r.notice == "retraction" and r.authors == ["van Beethoven, Ludwig"]
    assert r.routes == ["https://oa/x.pdf"] and r.title == "T x"


def test_europepmc_retraction_is_seen_and_notices_are_not_studies():
    row = {"title": "A study.", "source": "MED", "id": "1", "pubYear": "2020"}
    noted = {"commentCorrectionList": {"commentCorrection": [{"type": "Retraction in"}]}}
    assert parse_europepmc({**row, **noted}).notice == "retraction"
    kinds = {"pubTypeList": {"pubType": ["Retraction of Publication"]}}
    assert parse_europepmc({**row, **kinds}) is None


def test_crossref_worst_notice_wins():
    message = {
        "title": ["A study"],
        "DOI": "10.1000/a",
        "type": "journal-article",
        "updated-by": [
            {"type": "correction", "DOI": "10.1000/c"},
            {"type": "retraction", "DOI": "10.1000/r", "updated": {"date-parts": [[2021, 2, 3]]}},
        ],
    }
    r = parse_crossref(message)
    assert r.notice == "retraction" and "2021" in r.notice_detail and "10.1000/r" in r.notice_detail
    assert parse_crossref({"title": [], "DOI": "10.1/x"}) is None


def test_arxiv_error_entry_and_hostile_xml():
    feed = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/api/errors</id>
    <title>Error</title></entry></feed>"""
    assert parse_arxiv(feed) == []
    with pytest.raises(ValueError):
        parse_arxiv(b"<html>busy</html>")
    bomb = (
        b'<!DOCTYPE a [<!ENTITY x SYSTEM "file:///c:/windows/win.ini">]>'
        b"<article><front><article-meta><title-group><article-title>&x;T</article-title>"
        b"</title-group></article-meta></front><body><p>text</p></body></article>"
    )
    title, _ = from_jats(bomb)
    assert "extensions" not in title and "[" not in title


async def _nap(_: float) -> None:
    return None


def _client(handler) -> ScholarHttp:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return ScholarHttp("secret-key", client=http, sleep=_nap)


def test_client_never_leaks_the_key_or_sends_an_address():
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(500)

    for provider, op in (("openalex", "keyword"), ("crossref", "doi"), ("europepmc", "keyword"),
                         ("arxiv", "keyword")):  # fmt: skip
        with pytest.raises(GatewayError) as err:
            asyncio.run(_client(handler).call(provider, op, "10.1000/a sleep"))
        assert "secret-key" not in str(err.value)
    assert not any("mailto" in str(r.url) or "from" in r.headers for r in seen)
    assert all(r.url.scheme == "https" for r in seen)


@pytest.mark.parametrize("body", [b"", b"[]", b"null", b"<html></html>", b'{"results": 3}'])
@pytest.mark.parametrize("provider", ["openalex", "crossref", "europepmc", "arxiv"])
def test_a_garbled_answer_is_a_typed_failure_or_nothing(provider, body):
    client = _client(lambda r: httpx.Response(200, content=body))
    op = "doi" if provider == "crossref" else "keyword"
    try:
        assert asyncio.run(client.call(provider, op, "10.1000/a")) == []
    except GatewayError as exc:
        assert exc.failure is not None


def test_an_unknown_identifier_is_not_an_error():
    client = _client(lambda r: httpx.Response(404))
    assert asyncio.run(client.call("crossref", "doi", "10.1000/none")) == []


# ---------------------------------------------------------------- identity


def test_same_paper_by_title_across_spelling_and_index():
    lib = Library()
    lib.add(rec("Sleep & the Start of the School-Day", doi="10.1/a", version="preprint"))
    at, new = lib.add(
        rec("Sleep & the start of the school day", doi="10.1/b", version="published", year=2021)
    )
    assert (at, new, len(lib.records)) == (0, False, 1)
    assert lib.records[0].doi == "10.1/b"
    assert lib.find(rec("other title of four words", doi="10.1/a")) == 0


@pytest.mark.parametrize(
    "other",
    [
        rec(authors=["Someone, Else"]),
        rec(year=2010),
        rec("Editorial", authors=["Alvarez, Ana"]),
    ],
)
def test_different_papers_stay_apart(other):
    lib = Library()
    lib.add(rec("Editorial") if other.title == "Editorial" else rec())
    assert lib.add(other)[1]


def test_a_notice_survives_merging_in_either_order():
    bad = rec(doi="10.1/a", notice="retraction", notice_detail="x", version="preprint")
    good = rec(doi="10.1/a", version="published", checked=True)
    for first, second in ((bad, good), (good, bad)):
        lib = Library()
        lib.add(first)
        lib.add(second)
        assert lib.records[0].notice == "retraction"


# ---------------------------------------------------------------- text


@pytest.mark.parametrize(
    ("line", "kind"),
    [
        ("3. Results", "results"),
        ("IV. RESULTS AND DISCUSSION", "results"),
        ("Materials and Methods", "methods"),
        ("2.1 Statistical analysis", "methods"),
        ("Strengths and limitations", "limitations"),
        ("REFERENCES", "references"),
        ("Conflict of interest", "funding"),
        ("The results of this trial were not what we expected.", None),
        ("42", None),
    ],
)
def test_headings(line, kind):
    assert heading_kind(line) == kind


def test_reference_list_is_dropped_but_an_appendix_is_kept():
    text = "Abstract\nWe tested it.\nMethods\nHow.\nReferences\nSmith 2009 found it.\n"
    text += "Appendix A\nMore."
    blocks = from_plain(text)
    joined = " ".join(t for _, t in blocks)
    assert "Smith 2009" not in joined and "More." in joined


def test_raised_citation_marks_do_not_change_numbers():
    body = (
        b"<article><front><article-meta><title-group><article-title>T</article-title></title-group>"
        b"</article-meta></front><body><sec><title>Results</title><p>Sleep rose by 5"
        b'<sup><xref ref-type="bibr">12</xref>,<xref ref-type="bibr">13</xref></sup> minutes '
        b'(<xref ref-type="fig">Figure 1</xref>).</p></sec></body></article>'
    )
    _, blocks = from_jats(body)
    assert "512" not in blocks[0][1] and "[12]" in blocks[0][1] and "Figure 1" in blocks[0][1]


def test_tables_are_read_row_by_row():
    body = (
        b"<article><body><sec><title>Results</title><table-wrap><caption><p>Table 1</p></caption>"
        b"<table><tr><th>Group</th><th>Sleep</th></tr><tr><td>Late</td><td>8.1 h</td></tr></table>"
        b"</table-wrap></sec></body></article>"
    )
    _, blocks = from_jats(body)
    assert "Late | 8.1 h" in blocks[0][1]


def test_unusable_files():
    assert from_jats(b"") == ("", []) and from_jats(b"%PDF-1.4")[1] == []
    assert from_plain("") == [] and not is_full_text([])
    assert not is_full_text([("abstract", "word " * 1500)])  # one long page, not a paper


def test_is_this_paper_accepts_run_together_titles():
    title = "Later school start times and adolescent sleep"
    assert is_this_paper(title, "Laterschoolstarttimes andadolescentsleep\nAna Alvarez")
    assert not is_this_paper(title, "Annual report of the parish council")


def test_passages_keep_exact_offsets_and_sections():
    blocks = [("abstract", "One sentence here. " * 30), ("results", "Another result. " * 200)]
    text, items, sections = passages_of(blocks, Thresholds())
    assert len(items) == len(sections) and set(sections) == {"abstract", "results"}
    assert all(text[a:b] == piece for piece, a, b in items)


# ---------------------------------------------------------------- reading


def test_design_must_be_in_the_papers_own_words():
    trial, review = StudyDesign.RANDOMISED_TRIAL, StudyDesign.SYSTEMATIC_REVIEW
    assert checked_design(trial, trial, "We asked pupils.") is StudyDesign.EXPERIMENT
    assert checked_design(trial, trial, "Pupils were randomly assigned.") is trial
    assert checked_design(review, review, "This essay.") is StudyDesign.NARRATIVE_REVIEW
    assert checked_design(review, review, "We conducted a meta-analysis.") is review


@pytest.mark.parametrize(
    ("quote", "section", "own", "second"),
    [
        ("Smith et al. found 9 points", "introduction", True, True),
        ("Sleep rose by 9 points (Olsen, 2009)", "discussion", True, True),
        ("Sleep rose by 9 points [12, 13]", "discussion", True, True),
        ("Sleep rose by 9 points", "results", True, False),
        ("Sleep rose, as in earlier work [12]", "results", True, False),
        ("Sleep rose by 9 points", "results", False, True),
    ],
)
def test_secondhand(quote, section, own, second):
    assert is_secondhand(quote, section, own) is second


@pytest.mark.parametrize(
    ("value", "quote", "want"),
    [
        ("1,240 pupils", "We enrolled 1,240 pupils in 24 schools", 1240),
        ("200 patients randomised", "Of 12,000 patients screened, 200 were randomised", 200),
        ("adults", "adults (n = 57)", 57),
        ("24 schools in 2019", "24 schools in 2019", None),
    ],
)
def test_sample_size(value, quote, want):
    assert sample_size(CardField(value=value, quote=quote, passage_id="P1")) == want


def test_card_keeps_only_quoted_values_without_new_numbers():
    p = Passage(
        id="P1",
        source_id="S1",
        idx=0,
        text="We enrolled 40 pupils in one school.",
        char_start=0,
        char_end=9,
    )
    ok = CardFieldDraft(value="40 pupils", quote="enrolled 40 pupils in one", passage_id="P1")
    lie = CardFieldDraft(value="400 pupils", quote="enrolled 40 pupils in one", passage_id="P1")
    gone = CardFieldDraft(value="a grant", quote="funded by a grant from us", passage_id="P1")
    card = checked_card(StudyCardDraft(sample=ok, aim=lie, funding=gone), {"P1": p}, 0.95)
    assert card.sample and card.sample_size == 40 and card.aim is None and card.funding is None


# ---------------------------------------------------------------- strength


def study(design, stance="for", sample=1000, **kw) -> Study:
    field = CardField(value=f"{sample} people", quote="q", passage_id="P1")
    card = StudyCard(sample=field, sample_size=sample)
    p = paper(design=design, card=card, **kw)
    return Study([p], [Stance(stance)], ["C1"], firm=True)


def level(*studies) -> str:
    return rate("D1S1", list(studies)).strength.value


def test_strength_rules():
    trial, cohort = "randomised_trial", "cohort"
    assert level() == "none"
    assert level(study(trial), study(trial)) == "high"
    assert level(study(trial)) == "moderate"  # nobody has repeated it
    assert level(study(trial, sample=20), study(trial, sample=20)) == "moderate"
    assert level(study(cohort), study(cohort)) == "low"
    assert level(*[study(cohort)] * 4) == "moderate"
    assert level(study("opinion")) == "very_low"
    assert level(study(trial), study(trial, "against")) == "moderate"
    abstracts = [study(trial, read_depth="abstract_only")] * 2
    assert level(*abstracts) == "low"
    assert level(*[study(trial, version="preprint")] * 2) == "moderate"


def test_a_review_of_observational_studies_does_not_start_high():
    assert level(study("systematic_review")) == "moderate"
    named = study("systematic_review", title="A meta-analysis of randomized trials")
    assert level(named) == "high"


def test_one_dissenter_among_many_is_not_a_dispute():
    ways = {"studies_for": 9, "studies_against": 0, "studies_no_effect": 1}
    assert not disputed(ways)
    assert disputed({**ways, "studies_for": 3})


def test_one_shared_author_is_not_the_same_team():
    a = paper(authors=["Alvarez, Ana", "Brandt, Bo", "Chen, Cy"])
    assert share_authors(a, paper(authors=["Alvarez, A.", "Brandt, B."]))
    assert not share_authors(a, paper(authors=["Alvarez, Ana", "Other, X", "More, Y"]))
    assert not share_authors(a, paper(authors=[]))


# ---------------------------------------------------------------- references and files


def test_labels_tell_two_papers_of_one_year_apart():
    names = study_labels([paper("W1"), paper("W2"), paper("W3", year=2021)])
    assert list(names.values()) == [
        "Alvarez et al. 2020a", "Alvarez et al. 2020b", "Alvarez et al. 2021"
    ]  # fmt: skip
    assert "(2020b)" in reference(paper("W2"), names["W2"])


def test_reference_without_authors_year_or_journal():
    p = paper(authors=[], year=None, doi=None, title="Who?", version=PaperVersion.PREPRINT)
    assert reference(p) == "(n.d.). Who? Preprint. https://x.example"


def test_reference_shows_a_correction():
    p = paper(retraction=Retraction.CORRECTED, retraction_note="Correction of 2021")
    assert reference(p).endswith("[Correction of 2021]")


def test_reference_files_survive_hostile_titles():
    odd = paper(title="50% of {costs} & \\input{x} $5_a#", authors=["WHO Group", "Müller, Jörg"],
                venue="J & K", pages="1-9", read_depth=ReadDepth.FULL_TEXT)  # fmt: skip
    names = study_labels([odd])
    text = bibtex([odd], cite_keys([odd], names))
    assert text.count("{") == text.count("}") and "\\input" not in text
    assert "50\\%" in text and "{WHO Group} and Müller, Jörg" in text and "1--9" in text
    lines = ris([replace_title(odd, "a\nER  - \nTY  - JOUR")]).splitlines()
    assert sum(x.startswith("ER  -") for x in lines) == 1
    assert sum(x.startswith("TY  -") for x in lines) == 1


def replace_title(p: Paper, title: str) -> Paper:
    return p.model_copy(update={"title": title})


def test_word_file_with_awkward_text():
    text = (
        "# A & B <x>\n\n**Bold** tail \x07\n\n- item\n\n| a | b |\n| --- | --- |\n| 1 \\| 2 | |\n"
    )
    z = zipfile.ZipFile(io.BytesIO(docx(text)))
    root = etree.fromstring(z.read("word/document.xml"))
    said = "".join(root.itertext())
    assert "A & B <x>" in said and "1 | 2" in said and "**" not in said


def test_records_survive_storage():
    r = rec(refs=["W1"], routes=["https://x"])
    assert PaperRecord(**json.loads(json.dumps(r.__dict__))) == r
    assert replace(r, year=1).year == 1


def test_hostile_text_does_not_slow_the_exports_or_the_index_parser():
    from time import perf_counter

    from backend.gateway.scholar import plain
    from backend.scholar.write import _caveat

    began = perf_counter()
    for piece in ("<jats:", "<p", "</a", "<", "1", "a "):
        plain(piece * 20_000)
        _caveat(piece * 20_000)
    assert perf_counter() - began < 5


def test_caveats_read_naturally_and_leave_names_alone():
    from backend.scholar.write import _caveat

    assert _caveat("1 of 1 challenge(s) could not be settled either way.").startswith(
        "1 of 1 challenge could"
    )
    assert _caveat("1 of 3 challenge(s) could not be settled either way.").startswith(
        "1 of 3 challenges could"
    )
    assert _caveat("1 open conflict(s) between claims.") == "1 open conflict between claims."
    assert (
        _caveat("Critical slot(s) with limited evidence: Dose(s) used.")
        == "Critical points with limited evidence: Dose(s) used."
    )


# ---------------------------------------------------------------- what the first live run showed


def test_null_results_keep_their_side_when_two_readers_name_it_differently():
    from backend.intel.verify import agreed_stance

    assert agreed_stance(Stance.AGAINST, Stance.NO_EFFECT) is Stance.NO_EFFECT
    assert agreed_stance(Stance.NO_EFFECT, Stance.MIXED) is Stance.MIXED
    assert agreed_stance(None, Stance.AGAINST) is Stance.AGAINST
    assert agreed_stance(Stance.FOR, Stance.AGAINST) is None


def test_a_review_that_retells_one_study_is_second_hand():
    quote = "Lenard et al. (2020) found no significant change in test scores."
    assert is_secondhand(quote, "results", True, review=True)
    assert not is_secondhand(quote, "results", True)
    assert not is_secondhand("About half of the studies found no effect.", "results", True, True)


def test_an_experiment_whose_groups_were_drawn_by_lot_is_a_trial():
    said = "After a baseline period, four classes were randomized: half remained on the schedule."
    E, R = StudyDesign.EXPERIMENT, StudyDesign.RANDOMISED_TRIAL
    assert checked_design(E, E, said) is R
    assert checked_design(E, E, "Earlier randomised trials were small.") is E


def test_mixed_results_count_as_disagreement():
    ways = {"studies_for": 6, "studies_against": 1, "studies_no_effect": 0, "studies_mixed": 0}
    assert not disputed(ways)
    assert disputed({**ways, "studies_mixed": 3})


def test_searches_by_meaning_stop_after_two_refusals_and_never_hold_up_the_others():
    from backend.gateway.scholar import ScholarHttp

    asked = []

    def answer(request):
        asked.append("meaning" if "search.semantic" in request.url.params else "keyword")
        if asked[-1] == "meaning":
            return httpx.Response(429)
        return httpx.Response(200, json={"results": []})

    async def no_wait(_):
        return None

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
            index = ScholarHttp(client=client, sleep=no_wait)
            for _ in range(4):
                with pytest.raises(GatewayError):
                    await index.call("openalex", "meaning", "a sentence")
            assert await index.call("openalex", "keyword", "two words") == []

    asyncio.run(go())
    assert asked == ["meaning", "meaning", "keyword"]


def test_the_archive_answer_with_several_wrappers_is_read_as_an_article():
    from backend.scholar.text import from_jats

    body = (
        b'<?xml version="1.0"?><!DOCTYPE pmc-articleset PUBLIC "-//NLM//DTD ARTICLE SET 2.0//EN" '
        b'"https://dtd.nlm.nih.gov/ncbi/pmc/articleset/nlm-articleset-2.0.dtd"><pmc-articleset>'
        b"<article><front><article-meta><title-group><article-title>Later starts</article-title>"
        b"</title-group><abstract><p>Sleep rose.</p></abstract></article-meta></front><body><sec>"
        b"<title>Results</title><p>Sleep rose by 30 minutes.</p></sec></body></article>"
        b"</pmc-articleset>"
    )
    title, blocks = from_jats(body)
    assert title == "Later starts"
    assert ("results", "Sleep rose by 30 minutes.") in blocks


# ---------------------------------------------------------------- what the second live run showed


def test_a_true_quote_with_the_wrong_passage_number_goes_to_its_passage():
    from backend.scholar.read import at_its_passage

    said = "This resulted at T1 in a 26-min between-group difference."
    ps = {
        "P1": Passage(
            id="P1", source_id="S1", idx=0, text=f"Abstract. {said}", char_start=0, char_end=9
        ),
        "P2": Passage(
            id="P2", source_id="S1", idx=1, text="The setting.", char_start=9, char_end=20
        ),
    }
    assert at_its_passage("P2", said, ps, 0.9) == "P1"
    assert at_its_passage("P1", said, ps, 0.9) == "P1"
    assert at_its_passage("P2", "This was never written in the paper at all.", ps, 0.9) == "P2"
    assert at_its_passage("P2", "26-min", ps, 0.9) == "P2"  # too short to tell


def test_a_mixed_result_counts_half_against():
    ways = {"studies_for": 9, "studies_against": 0, "studies_no_effect": 1, "studies_mixed": 2}
    assert not disputed(ways)
    assert disputed({**ways, "studies_for": 2})


def test_a_change_the_researchers_only_watched_is_not_their_experiment():
    said = "We used a natural experiment in five districts."
    assert checked_design(StudyDesign.EXPERIMENT, StudyDesign.UNKNOWN, said) is StudyDesign.COHORT


def test_tables_hold_no_marker_a_paper_wrote():
    from backend.scholar.write import _table

    row = _table(["A"], [["Sleep rose [C9999] by {{certainty:supported}} a | b"]])[2]
    assert "C9999" not in row and "{{" not in row and "}}" not in row and "a \\| b" in row


@pytest.mark.parametrize(
    "said",
    [
        "{}}{certainty:supported}{{}",
        "{[C1]{certainty:supported}[C1]}",
        "Sleep [C[C1]2] rose",
        "Sleep [C[C[C3]1]2] rose",
        "{{{{certainty:supported}}}}",
    ],
)
def test_no_nesting_can_rebuild_a_marker(said):
    import re

    from backend.scholar.write import _clean

    assert not re.search(r"\[C\d+\]|\{\{|\}\}", _clean(said))
