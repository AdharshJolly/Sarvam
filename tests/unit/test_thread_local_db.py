"""Parallel web requests must not share one SQLite connection."""

from concurrent.futures import ThreadPoolExecutor

from backend.store.db import ThreadLocalConnection, init_db


def test_parallel_reads_and_writes_do_not_collide(tmp_path):
    path = tmp_path / "t.db"
    init_db(path).close()
    conn = ThreadLocalConnection(path)

    def work(i: int) -> int:
        for n in range(40):
            conn.execute(
                "INSERT INTO runs (id, question, scope_json, mode, budget_json, status, started_at)"
                " VALUES (?, 'q', '{}', 'LIVE', '{}', 'queued', 'now')",
                (f"R{i}-{n}",),
            )
            conn.commit()
            conn.execute("SELECT * FROM runs WHERE id=?", (f"R{i}-{n}",)).fetchone()
        return i

    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(work, range(8))) == list(range(8))
    assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 320
    conn.close()
