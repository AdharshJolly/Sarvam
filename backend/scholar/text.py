"""The text of a paper, cut at its headings (CL-41).

A paper is not one long page: the same sentence means "we found" under Results and "others found"
under Background. Text is kept as (section, paragraphs) blocks, whichever format it came in. The
reference list is dropped, because a quote from it is never evidence.
"""

from __future__ import annotations

import re

from backend.gateway.scholar import safe_xml
from backend.pipeline.extract import split_passages
from backend.scholar.identify import title_words
from contracts.config import Thresholds

FULL_TEXT_WORDS = 1200  # shorter than this is an abstract page, a letter or a preview
KINDS = ("abstract", "introduction", "methods", "results", "discussion", "limitations",
         "conclusion", "funding", "other")  # fmt: skip

# First match wins, so the narrow headings come before the wide ones.
_HEADINGS = (
    ("references", r"references( cited)?|bibliography|literature cited|works cited"),
    ("abstract", r"abstract|summary|highlights|key (points|messages)"),
    ("funding", r"funding.*|financial (support|disclosure).*|(declaration of )?"
                r"(competing|conflicts? of) interests?.*|acknowledge?ments?.*"
                r"|role of the funding.*"),
    ("limitations", r"(strengths and )?limitations.*|threats to validity"),
    ("results", r"(main |key )?(results?|findings)( and discussions?)?|experiments?( and results)?"
                r"|experimental results|evaluation( results)?|outcomes"),
    ("methods", r"(materials? and |data and |study )?methods?( and materials?| and data)?"
                r"|methodology|(research |study |experimental )design|experimental (setup|section)"
                r"|procedures?|participants|data( sources?| collection)?|statistical analys[ie]s"
                r"|search strategy|patients and methods|subjects and methods"),
    ("discussion", r"(general )?discussions?( and conclusions?)?|implications.*"),
    ("conclusion", r"conclusions?( and .*)?|concluding remarks"),
    ("introduction", r"introduction|background( and .*)?|related works?|literature review"
                     r"|theoretical (background|framework)"),
    ("other", r"(supplementary|supporting) .*|appendix.*|abbreviations|keywords|data availability.*"
              r"|author contributions?.*|ethics.*"),
)  # fmt: skip
_COMPILED = tuple((kind, re.compile(rf"(?:{p})", re.I)) for kind, p in _HEADINGS)
_NUMBERING = re.compile(r"^\s*(?:(?:section\s+)?(?:\d+(?:\.\d+)*|[IVX]{1,4}|[A-H])[.):]?\s+)?")

Block = tuple[str, str]  # (section kind, text)


def heading_kind(line: str) -> str | None:
    """The kind of section a line opens, or None when it is not a heading."""
    text = _NUMBERING.sub("", line.strip().strip("#*")).strip().rstrip(".:").strip()
    if not text or len(text.split()) > 7 or len(text) > 70:
        return None
    return next((kind for kind, p in _COMPILED if p.fullmatch(text)), None)


def from_plain(text: str) -> list[Block]:
    """Blocks of text whose headings stand on their own line (PDF and web pages)."""
    out: list[tuple[str, list[str]]] = [("abstract", [])]
    seen_results = False
    for line in text.split("\n"):
        kind = heading_kind(line)
        if kind is None:
            run_in = re.match(r"\s*(abstract|summary)\s*[:.\u2014-]\s+(?=\w)", line, re.I)
            if run_in and len(out) == 1:
                line = line[run_in.end() :]
            out[-1][1].append(line)
            continue
        seen_results = seen_results or kind in ("results", "methods", "introduction")
        if kind == "references" and (seen_results or len(out) > 2):
            out.append(("references", []))
        elif kind != "references":
            out.append((kind, []))
    return [(k, t) for k, ls in out if k != "references" and (t := "\n".join(ls).strip())]


def from_jats(body: bytes) -> tuple[str, list[Block]]:
    """(title, blocks) of a JATS article, the format Europe PMC serves. ("", []) when unusable."""
    root = safe_xml(body)
    if root is None:
        return "", []
    for bad in root.xpath("//ref-list | //table-wrap//graphic"):
        _drop(bad)
    for mark in root.xpath("//xref[@ref-type='bibr']"):
        # A raised citation mark must not run into the number before it ("5" and "12" as "512").
        said = "".join(mark.itertext()).strip()
        if re.fullmatch(r"[\d,\s\u2013-]+", said):
            for child in list(mark):
                mark.remove(child)
            mark.text = f" [{said}]"
    title = " ".join(" ".join(root.xpath("(//article-title)[1]//text()")).split())
    blocks: list[Block] = []

    def inside(el, top) -> bool:
        for parent in el.iterancestors():
            if parent is top:
                return False
            if parent.tag in ("p", "td", "th", "caption"):
                return True
        return False

    def text_of(node) -> str:
        parts = []
        for el in node.iter("p", "td", "th"):
            if inside(el, node):
                continue  # the element around it already gave this text
            line = " ".join("".join(el.itertext()).split())
            if line:
                parts.append(line)
        return "\n".join(parts)

    def rows_of(table) -> list[str]:
        out = []
        for tr in table.iter("tr"):
            if inside(tr, table):
                continue
            cells = [" ".join("".join(c.itertext()).split()) for c in tr if c.tag in ("td", "th")]
            if any(cells):
                out.append(" | ".join(cells))
        return out

    def walk(sec, inherited: str) -> None:
        heading = " ".join("".join(sec.find("title").itertext()).split()) if (
            sec.find("title") is not None
        ) else ""  # fmt: skip
        kind = heading_kind(heading) or inherited
        lines: list[str] = []

        def flush() -> None:
            if lines:
                blocks.append((kind, "\n".join(lines)))
                lines.clear()

        for child in sec:
            if not isinstance(child.tag, str):
                continue
            if child.tag == "sec":
                flush()
                walk(child, kind)
            elif child.tag == "table-wrap":
                caption = " ".join("".join(child.xpath("string(caption)")).split())
                lines += [caption] if caption else []
                lines += rows_of(child)
            elif child.tag != "title":
                own = text_of(child) if child.tag != "p" else " ".join(
                    "".join(child.itertext()).split()
                )  # fmt: skip
                if own:
                    lines.append(own)
        flush()

    for abstract in root.xpath("//article-meta/abstract[not(@abstract-type)]"):
        text = text_of(abstract) or " ".join("".join(abstract.itertext()).split())
        if text:
            blocks.append(("abstract", text))
    for part in root.xpath("//body"):
        walk(part, "other")
    for part in root.xpath("//back/ack | //back/fn-group | //funding-group/funding-statement"):
        text = " ".join("".join(part.itertext()).split())
        if text:
            blocks.append(("funding", text))
    return title, blocks


def _drop(node) -> None:
    parent = node.getparent()
    if parent is None:
        return
    if node.tail:
        prev = node.getprevious()
        if prev is not None:
            prev.tail = (prev.tail or "") + node.tail
        else:
            parent.text = (parent.text or "") + node.tail
    parent.remove(node)


def cap(blocks: list[Block], limit: int) -> list[Block]:
    out, left = [], limit
    for kind, text in blocks:
        if left <= 0:
            break
        out.append((kind, text[:left]))
        left -= len(text)
    return out


def is_full_text(blocks: list[Block]) -> bool:
    """A paper's own text, not a landing page: long enough and with a body beyond the abstract."""
    words = sum(len(t.split()) for _, t in blocks)
    body = {k for k, _ in blocks} & {"methods", "results", "discussion", "conclusion"}
    return words >= FULL_TEXT_WORDS and (bool(body) or words >= 2 * FULL_TEXT_WORDS)


def is_this_paper(title: str, text: str) -> bool:
    """Does the text open with this paper's title? An index can point at the wrong file."""
    want = [w for w in title_words(title) if len(w) > 3]
    if not want:
        return True
    have = set(title_words(text[:6000]))
    joined = "".join(title_words(text[:6000]))  # PDF text can lose the spaces inside a title
    return sum(w in have or w in joined for w in want) >= 0.7 * len(want)


def passages_of(
    blocks: list[Block], thresholds: Thresholds
) -> tuple[str, list[tuple[str, int, int]], list[str | None]]:
    """(stored text, passages with offsets into it, section of each passage). A passage never
    crosses a heading."""
    text, items, sections = "", [], []
    for kind, block in blocks:
        start = len(text)
        for piece, a, b in split_passages(block, thresholds):
            items.append((piece, start + a, start + b))
            sections.append(kind)
        text += block + "\n\n"
    return text.rstrip(), items, sections
