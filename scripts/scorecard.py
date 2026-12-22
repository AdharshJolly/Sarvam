"""Measure a finished run from its database: is the evidence on topic, authoritative and complete?

    uv run python scripts/scorecard.py data/sarvam.db [run_id]

Counts only; no model is asked to grade anything.
"""

from __future__ import annotations

import re
import sqlite3
import sys


def score(conn: sqlite3.Connection, run_id: str) -> dict[str, object]:
    def rows(sql: str) -> list[sqlite3.Row]:
        return conn.execute(sql, (run_id,)).fetchall()

    def one(sql: str) -> int:
        return rows(sql)[0][0] or 0

    claims = rows("SELECT text, status FROM claims WHERE run_id=?")
    kept = [c["text"] for c in claims if c["status"] != "rejected"]
    facts = {" ".join(re.findall(r"[a-z0-9]+", t.lower())) for t in kept}
    used = rows(
        "SELECT DISTINCT s.id, s.authority_tier, s.source_type FROM claims c"
        " JOIN passages p ON p.id=c.passage_id JOIN sources s ON s.id=p.source_id"
        " WHERE c.run_id=? AND c.status!='rejected'"
    )
    cells = rows(
        "SELECT state FROM coverage WHERE run_id=?1 AND round="
        "(SELECT MAX(round) FROM coverage WHERE run_id=?1)"
    )
    states = [c["state"] for c in cells]
    off_topic = one(
        "SELECT COUNT(*) FROM evidence_links l JOIN claims c ON c.id=l.claim_id"
        " WHERE c.run_id=? AND l.verdict_rationale LIKE 'Off topic%'"
    )
    background = one(
        "SELECT COUNT(*) FROM evidence_links l JOIN claims c ON c.id=l.claim_id"
        " WHERE c.run_id=? AND l.verdict_rationale LIKE 'Background only%'"
    )
    return {
        "claims kept": len(kept),
        "claims rejected": len(claims) - len(kept),
        "  of which off topic": off_topic,
        "background only (capped at partial)": background,
        "repeated facts among kept claims": len(kept) - len(facts),
        "sources cited by kept claims": len(used),
        "  tier 1 or 2 among them": sum(1 for u in used if u["authority_tier"] < 3),
        "pages found": one("SELECT COUNT(*) FROM sources WHERE run_id=?"),
        "pages read": one("SELECT COUNT(*) FROM sources WHERE run_id=? AND status='fetched'"),
        "  read from the search provider's copy": one(
            "SELECT COUNT(*) FROM sources WHERE run_id=? AND fail_reason='provider_text_fallback'"
        ),
        "slots green / amber / red": f"{states.count('GREEN')} / {states.count('AMBER')}"
        f" / {states.count('RED')}",
    }


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    conn = sqlite3.connect(sys.argv[1])
    conn.row_factory = sqlite3.Row
    run_id = (
        sys.argv[2]
        if len(sys.argv) > 2
        else conn.execute("SELECT id FROM runs ORDER BY started_at DESC LIMIT 1").fetchone()[0]
    )
    for name, value in score(conn, run_id).items():
        print(f"{name:40} {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
