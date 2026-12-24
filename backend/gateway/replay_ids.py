"""Run-local ids for REPLAY (CL-40).

Short ids (S12, P40, C7) are unique across the whole database, and they are part of the model
requests a recording is keyed by. A recording is made on an empty database, so on a database that
already holds a run the same request would carry other numbers and never be found. In REPLAY each
request is therefore written with the numbers the recording run used, and the recorded answer is
read back with this run's own. Rows are created in the same order in both runs, so a row's number
in the recording is its position among this run's rows.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

# prefix -> the run's row ids, oldest first (a number is never reused or skipped)
_QUERIES = {
    "S": "SELECT id FROM sources WHERE run_id = ?",
    "P": "SELECT p.id FROM passages p JOIN sources s ON s.id = p.source_id WHERE s.run_id = ?",
    "C": "SELECT id FROM claims WHERE run_id = ?",
    "X": "SELECT id FROM conflicts WHERE run_id = ?",
    "H": "SELECT id FROM challenges WHERE run_id = ?",
    "W": "SELECT id FROM papers WHERE run_id = ?",  # academic runs only
}
_ID = re.compile(r"[SPCXHW]\d+")
_ID_IN_TEXT = re.compile(r"\b[SPCXHW]\d+\b")


class ReplayIds:
    def __init__(self, conn: sqlite3.Connection, run_id: str) -> None:
        self._conn, self._run_id = conn, run_id

    def outgoing(self, payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
        """The payload in the recording's ids, and the way back for the ids it contains.

        Only whole values are ids; text is never touched ("the Ola S1 Pro" stays as it is).
        """
        local: dict[str, str] = {}
        for prefix, sql in _QUERIES.items():
            ids = sorted((r[0] for r in self._conn.execute(sql, (self._run_id,))), key=_number)
            local.update({own: f"{prefix}{n}" for n, own in enumerate(ids, 1)})
        back: dict[str, str] = {}

        def walk(value: Any) -> Any:
            if isinstance(value, dict):
                return {walk(k): walk(v) for k, v in value.items()}
            if isinstance(value, (list, tuple)):
                return [walk(v) for v in value]
            if isinstance(value, str) and _ID.fullmatch(value) and value in local:
                back[local[value]] = value
                return local[value]
            return value

        return walk(payload), back

    @staticmethod
    def incoming(text: str, back: dict[str, str]) -> str:
        """The recorded answer in this run's ids. Only ids that were in the request are changed."""
        if all(k == v for k, v in back.items()):
            return text
        return _ID_IN_TEXT.sub(lambda m: back.get(m.group(), m.group()), text)


def _number(row_id: str) -> int:
    return int(row_id[1:])
