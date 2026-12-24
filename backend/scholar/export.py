"""The files of a finished literature review (CL-41): Word and Markdown text, the evidence table,
the references for a reference manager, and the method. All are built from the stored report and the
stored papers, so they can never say more than the run found.
"""

from __future__ import annotations

import io
import json
import re
import sqlite3
import zipfile
from xml.sax.saxutils import escape

from backend.admin.export import _write as write_csv
from backend.scholar.identify import fold
from backend.scholar.judge import design_label
from backend.scholar.review import build_review, cited_papers
from backend.scholar.write import STRENGTH_WORDS, limits, method_lines, reference, study_labels
from backend.store import papers as shelf_store
from backend.store import repo
from contracts.models import Paper, PaperVersion, ReadDepth, Review, Run, Screening

FILES = {
    "review.docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "review.md": "text/markdown; charset=utf-8",
    "evidence.csv": "text/csv; charset=utf-8",
    "papers.csv": "text/csv; charset=utf-8",
    "references.bib": "application/x-bibtex; charset=utf-8",
    "references.ris": "application/x-research-info-systems; charset=utf-8",
    "method.md": "text/markdown; charset=utf-8",
    "review.zip": "application/zip",
}
CERTAINTY_WORDS = {
    "supported": "",  # the normal case needs no remark
    "contested": " (the studies disagree)",
    "single-origin": " (limited evidence)",
    "assumed": " (assumed)",
}


# ---------------------------------------------------------------- the text


def readable(conn: sqlite3.Connection, run_id: str, markdown: str, labels: dict[str, str]) -> str:
    """The report with author-year citations instead of internal ids."""
    paper_of = {sid: sp.paper.id for sid, sp in shelf_store.by_source(conn, run_id).items()}

    def label(cid: str) -> str:
        claim = repo.get_claim(conn, cid)
        passage = repo.get_passage(conn, claim.passage_id) if claim else None
        return labels.get(paper_of.get(passage.source_id, ""), "") if passage else ""

    def cite(m: re.Match) -> str:
        names = dict.fromkeys(n for i in re.findall(r"C\d+", m[0]) if (n := label(i)))
        return f"({'; '.join(names)})" if names else ""

    # These lines name the studies in words already.
    text = re.sub(
        r"^(- (?:For|Against|No effect): .*?)(?: \[C\d+\])+$", r"\1", markdown, flags=re.M
    )
    text = re.sub(
        r"(\d*)( ?)(\w+)\(s\)", lambda m: f"{m[1]}{m[2]}{m[3]}{'' if m[1] == '1' else 's'}", text
    )
    text = re.sub(r"\[C\d+\](?:\s*\[C\d+\])*", cite, text)
    text = re.sub(r"\s*\{\{certainty:([^}]*)\}\}", lambda m: CERTAINTY_WORDS.get(m[1], ""), text)
    # A sentence ends after its citation: "found X. (Smith 2020)" -> "found X (Smith 2020)."
    return re.sub(r"\. (\([^()\n]*\d{4}[a-z]?[^()\n]*\)(?: \([^()\n]*\))?)(?=\n|$)", r" \1.", text)


# ---------------------------------------------------------------- Word

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]")


def _run(text: str, bold: bool = False) -> str:
    props = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return f'<w:r>{props}<w:t xml:space="preserve">{escape(_BAD_XML.sub("", text))}</w:t></w:r>'


def _runs(text: str) -> str:
    return "".join(_run(t, i % 2 == 1) for i, t in enumerate(text.split("**")) if t)


def _para(text: str, style: str = "") -> str:
    props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{props}{_runs(text)}</w:p>"


def _cells(line: str) -> list[str]:
    inner = line.strip().removeprefix("|").removesuffix("|")
    return [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", inner)]


def _docx_table(rows: list[list[str]]) -> str:
    edges = "".join(
        f'<w:{e} w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
        for e in ("top", "left", "bottom", "right", "insideH", "insideV")
    )
    width = max(len(r) for r in rows)
    # A column gets room for what is in it, between fixed limits, so short ones stay narrow.
    need = [min(40, max([8, *(len(r[i]) for r in rows if i < len(r))])) for i in range(width)]
    widths = [9000 * n // sum(need) for n in need]
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    body = ""
    for i, row in enumerate(rows):
        head = "<w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>" if i == 0 else (
            "<w:trPr><w:cantSplit/></w:trPr>"
        )  # fmt: skip
        cells = "".join(
            f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/></w:tcPr>'
            f'<w:p><w:pPr><w:pStyle w:val="TableText"/></w:pPr>'
            f"{_run(c, bold=True) if i == 0 else _runs(c)}</w:p></w:tc>"
            for w, c in zip(widths, [*row, *[""] * (width - len(row))], strict=True)
        )
        body += f"<w:tr>{head}{cells}</w:tr>"
    return (
        f'<w:tbl><w:tblPr><w:tblW w:w="9000" w:type="dxa"/><w:tblBorders>{edges}</w:tblBorders>'
        '<w:tblLayout w:type="fixed"/><w:tblCellMar><w:left w:w="80" w:type="dxa"/>'
        '<w:right w:w="80" w:type="dxa"/></w:tblCellMar>'
        f"</w:tblPr><w:tblGrid>{grid}</w:tblGrid>{body}</w:tbl><w:p/>"
    )


def _style(sid: str, name: str, size: int, bold: bool, before: int, after: int, extra="") -> str:
    weight = "<w:b/>" if bold else ""
    return (
        f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/>'
        f'<w:basedOn w:val="Normal"/><w:pPr><w:spacing w:before="{before}" w:after="{after}"/>'
        f'{extra}</w:pPr><w:rPr>{weight}<w:sz w:val="{size}"/></w:rPr></w:style>'
    )


def _styles() -> str:
    def level(n: int) -> str:
        return f'<w:outlineLvl w:val="{n}"/>'

    return (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {_W}>'
        '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" '
        'w:cs="Calibri" w:eastAsia="Calibri"/><w:sz w:val="22"/></w:rPr></w:rPrDefault>'
        "</w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>'
        '<w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr></w:style>'
        + _style("Title", "Title", 40, True, 0, 240)
        + _style("Heading1", "heading 1", 30, True, 360, 120, level(0))
        + _style("Heading2", "heading 2", 25, True, 240, 80, level(1))
        + _style("TableText", "Table Text", 17, False, 20, 20)
        + _style("Reference", "Reference", 20, False, 0, 100,
                 '<w:ind w:left="480" w:hanging="480"/>')
        + _style("ListBullet", "List Bullet", 22, False, 0, 80,
                 '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
                 '<w:ind w:left="400" w:hanging="260"/>')
        + "</w:styles>"
    )  # fmt: skip


def docx(markdown: str) -> bytes:
    """A Word document from the restricted Markdown the report uses: headings, paragraphs, bullets
    and tables. Written directly, so no library is needed."""
    body: list[str] = []
    lines = markdown.split("\n")
    i = 0
    references = False
    while i < len(lines):
        line = lines[i].rstrip()
        if m := re.match(r"(#{1,3}) (.*)", line):
            references = m[2] == "References"
            style = {1: "Title", 2: "Heading1", 3: "Heading2"}[len(m[1])]
            body.append(_para(m[2], style))
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                if not re.fullmatch(r"[|\s:-]+", lines[i]):
                    rows.append(_cells(lines[i]))
                i += 1
            body.append(_docx_table(rows))
            continue
        elif line.startswith("- "):
            body.append(_para(line[2:], "Reference" if references else "ListBullet"))
        elif line:
            body.append(_para(line))
        i += 1
    document = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {_W}><w:body>'
        + "".join(body)
        + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1300" w:right="1300" '
        'w:bottom="1300" w:left="1300" w:header="700" w:footer="700" w:gutter="0"/></w:sectPr>'
        "</w:body></w:document>"
    )
    numbering = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:numbering {_W}>'
        '<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
        '<w:numFmt w:val="bullet"/><w:lvlText w:val="\u2022"/><w:lvlJc w:val="left"/></w:lvl>'
        '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>'
    )
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package = "http://schemas.openxmlformats.org/package/2006"
    word = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            f'{head}<Types xmlns="{package}/content-types"><Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/word/document.xml" ContentType="{word}.document.main+xml"/>'
            f'<Override PartName="/word/styles.xml" ContentType="{word}.styles+xml"/>'
            f'<Override PartName="/word/numbering.xml" ContentType="{word}.numbering+xml"/>'
            "</Types>",
        )
        z.writestr(
            "_rels/.rels",
            f'{head}<Relationships xmlns="{package}/relationships"><Relationship Id="rId1" '
            f'Type="{office}/officeDocument" Target="word/document.xml"/></Relationships>',
        )
        z.writestr(
            "word/_rels/document.xml.rels",
            f'{head}<Relationships xmlns="{package}/relationships"><Relationship Id="rId1" '
            f'Type="{office}/styles" Target="styles.xml"/><Relationship Id="rId2" '
            f'Type="{office}/numbering" Target="numbering.xml"/></Relationships>',
        )
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", _styles())
        z.writestr("word/numbering.xml", numbering)
    return out.getvalue()


# ---------------------------------------------------------------- tables

_CARD = ("aim", "sample", "setting", "method", "comparison", "outcome", "result", "uncertainty",
         "limitations", "funding", "data_source")  # fmt: skip


def evidence_csv(review: Review, labels: dict[str, str], names: dict[str, str], cited: set[str]):
    """One row per paper that was read, each value with the words of the paper behind it."""
    head = ["study", "title", "year", "journal", "doi", "design", "sample_size", "read",
            "retraction_check", "cited_in_review", "informs"]  # fmt: skip
    for name in _CARD:
        head += [name, f"{name}_quote"]
    rows: list[list[object]] = []
    for p in _read(review):
        row: list[object] = [
            labels[p.id],
            p.title,
            p.year or "",
            p.venue or "",
            p.doi or "",
            design_label(p.design),
            (p.card.sample_size if p.card else None) or "",
            p.read_depth.value.replace("_", " "),
            p.retraction.value,
            "yes" if p.id in cited else "no",
            "; ".join(names[s] for s in p.slot_ids if s in names),
        ]
        for name in _CARD:
            f = getattr(p.card, name) if p.card else None
            row += [f.value, f.quote] if f else ["not reported", ""]
        rows.append(row)
    return write_csv(head, rows)


def papers_csv(review: Review) -> str:
    """Every paper found, with what happened to it and why."""
    return write_csv(
        ["title", "authors", "year", "journal", "doi", "link", "found_by", "decision", "reason",
         "retraction_check"],
        [
            [
                p.title,
                "; ".join(p.authors),
                p.year or "",
                p.venue or "",
                p.doi or "",
                p.url,
                p.found_by.value,
                "read" if p.read_depth is not ReadDepth.NOT_READ else p.screening.value,
                p.screening_reason,
                p.retraction.value,
            ]
            for p in review.papers
        ],
    )  # fmt: skip


def _read(review: Review) -> list[Paper]:
    return [
        p
        for p in review.papers
        if p.read_depth is not ReadDepth.NOT_READ and p.screening is Screening.INCLUDED
    ]


# ---------------------------------------------------------------- reference managers


def cite_keys(papers: list[Paper], labels: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in papers:
        base = re.sub(r"[^a-z0-9]+", "", fold(labels[p.id]).replace("et al.", ""))
        base = base or f"paper{p.id.lower()}"
        key, n = base, 1
        while key in out.values():
            n += 1
            key = f"{base}-{n}"
        out[p.id] = key
    return out


def _tex(text: str) -> str:
    text = " ".join(text.replace("\\", " ").replace("{", "(").replace("}", ")").split())
    return re.sub(r"([&%$#_])", r"\\\1", text)


def _bib_type(p: Paper) -> str:
    if p.version is PaperVersion.PUBLISHED and p.venue:
        return "inproceedings" if re.search(r"proceed|conference", p.venue, re.I) else "article"
    return "misc"


def bibtex(papers: list[Paper], keys: dict[str, str]) -> str:
    out = []
    for p in papers:
        kind = _bib_type(p)
        venue = {"article": "journal", "inproceedings": "booktitle"}.get(kind, "howpublished")
        # A group name without a comma is one name: braces stop it being split.
        authors = [_tex(a) if "," in a else "{" + _tex(a) + "}" for a in p.authors]
        fields = {
            "title": "{" + _tex(p.title) + "}",
            "author": " and ".join(authors),
            "year": str(p.year or ""),
            venue: _tex(p.venue or ""),
            "volume": _tex(p.volume or ""),
            "number": _tex(p.issue or ""),
            "pages": _tex(p.pages or "").replace("-", "--"),
            "doi": (p.doi or "").replace("{", "").replace("}", ""),
            "url": p.url.replace("{", "%7B").replace("}", "%7D"),
            "eprint": p.arxiv_id or "",
            "note": _tex(p.retraction_note or "") if p.retraction.value != "clear" else "",
        }
        body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields.items() if v)
        out.append(f"@{kind}{{{keys[p.id]},\n{body}\n}}\n")
    return "\n".join(out)


def ris(papers: list[Paper]) -> str:
    out = []
    for p in papers:
        kind = {"article": "JOUR", "inproceedings": "CONF", "misc": "GEN"}[_bib_type(p)]
        start, _, end = (p.pages or "").partition("-")
        rows = [("TY", kind), ("TI", p.title)]
        rows += [("AU", a) for a in p.authors]
        rows += [("PY", str(p.year or "")), ("JO", p.venue or ""), ("VL", p.volume or "")]
        rows += [("IS", p.issue or ""), ("SP", start), ("EP", end), ("DO", p.doi or "")]
        rows += [("UR", p.url), ("N1", p.retraction_note or "")]
        lines = [f"{tag}  - {' '.join(v.split())}" for tag, v in rows if v.strip()]
        out.append("\r\n".join([*lines, "ER  - ", ""]))
    return "\r\n".join(out)


# ---------------------------------------------------------------- the method


def method_file(run: Run, review: Review, names: dict[str, str]) -> str:
    """What somebody else needs to repeat the search and to judge how it was done."""
    lines = [f"# Method: {' '.join(run.question.split())}", ""]
    lines += [f"Run {run.id}, {run.started_at.date().isoformat()}, produced with Sarvam.", ""]
    lines += ["## Summary", "", *method_lines(review, run), ""]
    lines += ["## Limits", "", *(f"- {x}" for x in limits(review)), ""]
    lines += ["## Points the review had to settle", ""]
    strength = {s.slot_id: s for s in review.strength}
    for sid, name in names.items():
        tested = review.protocol.propositions.get(sid) if review.protocol else None
        s = strength.get(sid)
        lines.append(f"- {name}." + (f' Statement tested: "{tested}"' if tested else ""))
        if s:
            lines.append(f"- Strength: {STRENGTH_WORDS[s.strength]}. {' '.join(s.reasons)}")
    lines += ["", "## Every search", ""]
    lines += ["| Date and time (UTC) | Index | Kind | Query | Records | New papers | Problem |"]
    lines += ["| --- | --- | --- | --- | --- | --- | --- |"]
    for q in review.searches:
        cells = [
            q.ts.strftime("%Y-%m-%d %H:%M"), q.provider, q.kind, q.query, str(q.results),
            str(q.new_papers), q.failure or "",
        ]  # fmt: skip
        lines.append(
            "| " + " | ".join(" ".join(c.replace("|", "\\|").split()) for c in cells) + " |"
        )
    lines += ["", "## Papers left out", ""]
    for why, n in sorted(review.counts.excluded_reasons.items()):
        lines.append(f"- {why}: {n}")
    lines += ["", "The full list, with the reason for each paper, is in papers.csv.", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- entry point


def build_file(conn: sqlite3.Connection, run: Run, name: str) -> bytes:
    """One of FILES for a run that has a report. KeyError for an unknown name, LookupError when
    there is no report yet."""
    if name not in FILES:
        raise KeyError(name)
    report = repo.build_report_view(conn, run.id)
    if report is None:
        raise LookupError(run.id)
    review = build_review(conn, run.id)
    labels = study_labels([p for p in review.papers if p.read_depth is not ReadDepth.NOT_READ])
    cited_ids = cited_papers(conn, run.id)
    by_id = {p.id: p for p in review.papers}
    cited = sorted((by_id[i] for i in cited_ids), key=lambda p: reference(p, labels[p.id]).lower())
    names = {s.id: s.name for s in repo.list_slots(conn, run.id)}

    def make(one: str) -> bytes:
        if one in ("review.docx", "review.md"):
            text = readable(conn, run.id, report.markdown, labels)
            return docx(text) if one == "review.docx" else text.encode("utf-8")
        if one == "evidence.csv":
            text = evidence_csv(review, labels, names, set(cited_ids))
        elif one == "papers.csv":
            text = papers_csv(review)
        elif one == "references.bib":
            return bibtex(cited, cite_keys(cited, labels)).encode("utf-8")
        elif one == "references.ris":
            return ris(cited).encode("utf-8")
        else:
            return method_file(run, review, names).encode("utf-8")
        return b"\xef\xbb\xbf" + text.encode("utf-8")  # Excel reads UTF-8 only with this mark

    if name != "review.zip":
        return make(name)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for one in FILES:
            if one != "review.zip":
                z.writestr(one, make(one))
        z.writestr("papers.json", json.dumps(review.model_dump(mode="json"), indent=1))
    return out.getvalue()
