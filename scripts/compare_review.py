"""Compare a finished literature review with a published one: what did it miss or see differently?

    uv run python scripts/compare_review.py data/sarvam.db reference.json [run_id]

The reference file is written by a person from the published review:

    {"review": "Author 2020, Journal",
     "studies": [{"title": "...", "doi": "10...."}],
     "findings": [{"point": "D1S1", "direction": "for", "strength": "moderate"}]}

`point` is the id of a key point of the run (they are printed), `direction` is for, against,
no_effect or mixed, as seen from that key point, and `strength` is optional. Nothing is searched,
fetched or judged by a model: this only counts.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

from backend.scholar.identify import title_words
from backend.scholar.review import build_review
from backend.store import repo
from contracts.models import EvidenceStrength, Paper, ReadDepth, Screening

LEVELS = ["none", "very_low", "low", "moderate", "high"]
DIRECTIONS = ("for", "against", "no_effect", "mixed")


def find_paper(study: dict, papers: list[Paper]) -> Paper | None:
    doi = (study.get("doi") or "").lower().removeprefix("https://doi.org/")
    words = title_words(study.get("title") or "")
    for p in papers:
        if (doi and (p.doi or "").lower() == doi) or (words and title_words(p.title) == words):
            return p
    return None


def place(p: Paper | None) -> str:
    """How far a study of the published review got here."""
    if p is None:
        return "not found"
    if p.screening is Screening.EXCLUDED:
        return "found, left out"
    if p.read_depth is ReadDepth.FULL_TEXT:
        return "read in full"
    return "abstract read" if p.read_depth is ReadDepth.ABSTRACT_ONLY else "found, not read"


def direction(s: EvidenceStrength) -> str | None:
    """Where most studies of a key point lean; without a majority the evidence is mixed."""
    votes = {"for": s.studies_for, "against": s.studies_against, "no_effect": s.studies_no_effect}
    total = sum(votes.values()) + s.studies_mixed
    if not total:
        return None
    best = max(votes, key=lambda k: votes[k])
    return best if votes[best] * 2 > total else "mixed"


def check(reference: dict, slots: set[str]) -> None:
    for f in reference.get("findings", []):
        if f.get("point") not in slots:
            raise ValueError(f"unknown key point {f.get('point')!r}; the run has {sorted(slots)}")
        if f.get("direction") not in DIRECTIONS:
            raise ValueError(f"direction must be one of {DIRECTIONS}, not {f.get('direction')!r}")
        if f.get("strength") not in (None, *LEVELS):
            raise ValueError(f"strength must be one of {LEVELS}, not {f.get('strength')!r}")


def compare(conn: sqlite3.Connection, run_id: str, reference: dict) -> dict:
    review = build_review(conn, run_id)
    strength = {s.slot_id: s for s in review.strength}
    check(reference, {s.id for s in repo.list_slots(conn, run_id)})
    studies = [
        (s.get("title") or s.get("doi"), place(find_paper(s, review.papers)))
        for s in reference.get("studies", [])
    ]
    findings = []
    for f in reference.get("findings", []):
        mine = strength.get(f["point"])
        got = direction(mine) if mine else None
        steps = None
        if mine and f.get("strength"):
            steps = LEVELS.index(mine.strength.value) - LEVELS.index(f["strength"])
        findings.append(
            {
                "point": f["point"],
                "theirs": f["direction"],
                "ours": got or "no evidence",
                "agrees": got == f["direction"],
                "strength_steps": steps,  # above 0: this review is more confident
            }
        )
    seen = [w for _, w in studies if w != "not found"]
    read = [w for w in seen if w in ("read in full", "abstract read")]
    return {
        "studies": studies,
        "found": len(seen),
        "read": len(read),
        "findings": findings,
        "agree": sum(f["agrees"] for f in findings),
        "too_confident": sum((f["strength_steps"] or 0) > 0 for f in findings),
    }


def main() -> None:
    if len(sys.argv) not in (3, 4):
        raise SystemExit(__doc__)
    conn = sqlite3.connect(f"file:{Path(sys.argv[1]).as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    newest = "SELECT id FROM runs WHERE research_type='academic' ORDER BY started_at DESC LIMIT 1"
    row = conn.execute(newest).fetchone()
    run_id = sys.argv[3] if len(sys.argv) == 4 else (row["id"] if row else "")
    if repo.get_run(conn, run_id) is None:
        raise SystemExit("No such literature review in this database")
    for s in repo.list_slots(conn, run_id):
        print(f"{s.id}  {s.name}: {s.description}")
    try:
        out = compare(conn, run_id, json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(f"\nStudies found {out['found']} of {len(out['studies'])}, read {out['read']}")
    for title, where in out["studies"]:
        print(f"  {where:16} {title}")
    print(f"\nSame direction on {out['agree']} of {len(out['findings'])} findings;"
          f" more confident than the published review on {out['too_confident']}")  # fmt: skip
    for f in out["findings"]:
        print(f"  {f['point']}: published {f['theirs']}, here {f['ours']},"
              f" strength steps {f['strength_steps']}")  # fmt: skip


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    main()
