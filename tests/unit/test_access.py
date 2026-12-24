"""Who may read and start what (CL-45): on a person's own computer, and on a shared server."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.ask import is_prose
from backend.limits import Attempts
from backend.scholar.text import from_jats
from contracts.config import Settings

READS = ("", "/state", "/claims/C1", "/report", "/files/review.md", "/search?q=sleep",
         "/questions", "/events")  # fmt: skip


def make(tmp_path, **kw) -> TestClient:
    return TestClient(create_app(Settings(env="test", db_path=tmp_path / "t.db", **kw)))


def account(c: TestClient, mail: str) -> dict:
    res = c.post(
        "/api/auth/register",
        json={"email": mail, "password": "secret-pass", "display_name": "A"},
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def start(c: TestClient, headers=None):
    return c.post("/api/runs", json={"question": "Q?"}, headers=headers or {})


@pytest.mark.parametrize("shared", [False, True])
def test_no_route_shows_somebody_elses_run(tmp_path, shared):
    with make(tmp_path, require_sign_in=shared) as c:
        mine, other = account(c, "a@example.org"), account(c, "b@example.org")
        rid = start(c, mine).json()["id"]
        c.app.state.db.execute("UPDATE runs SET status='completed' WHERE id=?", (rid,))
        c.app.state.db.commit()
        for path in READS:
            url = f"/api/runs/{rid}{path}"
            assert c.get(url).status_code == 403, path
            assert c.get(url, headers=other).status_code == 403, path
            assert c.get(url, headers=mine).status_code in (200, 404), path


def test_every_route_that_names_a_run_is_covered(tmp_path):
    with make(tmp_path) as c:
        paths = c.get("/openapi.json").json()["paths"]
        found = {p.removeprefix("/api/runs/{run_id}") for p, ops in paths.items()
                 if p.startswith("/api/runs/{run_id}") and "get" in ops}  # fmt: skip
        listed = {p.split("?")[0].replace("C1", "{claim_id}").replace("review.md", "{name}")
                  for p in READS}  # fmt: skip
        assert found == listed


def test_a_shared_server_asks_for_an_account(tmp_path):
    with make(tmp_path, require_sign_in=True) as c:
        assert start(c).status_code == 401
        assert c.get("/api/runs").status_code == 401
        c.app.state.db.execute(
            "INSERT INTO runs (id, question, mode, budget_json, started_at)"
            " VALUES ('Rold', 'q', 'LIVE', '{}', '2026-01-01T00:00:00+00:00')"
        )
        c.app.state.db.commit()
        me = account(c, "a@example.org")
        assert c.get("/api/runs/Rold/state", headers=me).status_code == 403
        assert c.get("/api/runs", headers=me).json() == []


def test_on_ones_own_computer_nothing_changes(tmp_path):
    with make(tmp_path) as c:
        rid = start(c).json()["id"]
        assert c.get(f"/api/runs/{rid}/state").status_code == 200
        assert len(c.get("/api/runs").json()) == 1


def test_a_deleted_accounts_research_is_not_left_open(tmp_path):
    with make(tmp_path) as c:
        me = account(c, "a@example.org")
        rid = start(c, me).json()["id"]
        c.delete("/api/auth/me", headers=me)
        assert c.get(f"/api/runs/{rid}/state").status_code == 403
        assert c.get("/api/runs").json() == []


def test_closed_registration_and_starting_quota(tmp_path):
    with make(tmp_path, registration_open=False) as c:
        body = {"email": "a@example.org", "password": "secret-pass", "display_name": "A"}
        assert c.post("/api/auth/register", json=body).status_code == 403
        assert c.get("/api/health").json()["registration_open"] is False
    with make(tmp_path, new_user_quota_usd=0.5) as c:
        me = account(c, "a@example.org")
        assert c.get("/api/auth/me/usage", headers=me).json()["quota_usd"] == 0.5
        assert start(c, me).status_code == 201
        assert start(c, me).status_code == 409  # one at a time under a limit


def test_production_defaults_are_the_careful_ones(tmp_path):
    st = Settings.from_env({"SARVAM_ENV": "production", "SARVAM_ADMIN_EMAILS": "boss@example.org"})
    assert (st.require_sign_in, st.registration_open, st.new_user_quota_usd) == (True, False, 1.0)
    st = Settings.from_env({"SARVAM_ENV": "production", "SARVAM_REGISTRATION_OPEN": "yes",
                            "SARVAM_ADMIN_EMAILS": "boss@example.org"})  # fmt: skip
    app = create_app(st.model_copy(update={"db_path": tmp_path / "p.db"}), runner=_never)
    with TestClient(app) as c:
        body = {"email": "Boss@example.org", "password": "secret-pass", "display_name": "A"}
        assert c.post("/api/auth/register", json=body).status_code == 403
        assert c.get("/docs").status_code == 404 or "swagger" not in c.get("/docs").text.lower()
        head = c.get("/api/health").headers
        assert head["x-content-type-options"] == "nosniff"
        assert "strict-transport-security" in head
    plain = Settings.from_env({})
    assert (plain.require_sign_in, plain.registration_open) == (False, True)


async def _never(*args) -> None:
    raise AssertionError("no run may start here")


def test_guessing_a_password_is_slowed_down(tmp_path):
    with make(tmp_path) as c:
        account(c, "a@example.org")
        account(c, "b@example.org")

        def sign_in(mail, password):
            return c.post("/api/auth/login", json={"email": mail, "password": password})

        for _ in range(10):
            assert sign_in("a@example.org", "wrong-pass").status_code == 401
        assert sign_in("a@example.org", "secret-pass").status_code == 429
        assert sign_in("b@example.org", "secret-pass").status_code == 200


def test_attempts_are_forgotten_with_time_and_bounded():
    now = [0.0]
    a = Attempts(2, 10, clock=lambda: now[0])
    a.add("x")
    a.add("x")
    assert a.blocked("x") and not a.blocked("y")
    now[0] = 11
    assert not a.blocked("x")


def test_a_very_large_request_is_refused(tmp_path):
    with make(tmp_path) as c:
        res = c.post("/api/runs", json={"question": "x" * 1_100_000})
        assert res.status_code == 413


def in_chunks(size: int):
    yield b'{"question": "'
    for _ in range(size // 1000):
        yield b"x" * 1000
    yield b'"}'


def test_a_body_without_a_declared_size_is_counted(tmp_path):
    kind = {"content-type": "application/json"}
    with make(tmp_path) as c:
        for path in ("/api/runs", "/api/auth/login", "/api/x/papers/file"):
            res = c.post(path, content=in_chunks(1_100_000), headers=kind)
            assert "content-length" not in res.request.headers
            assert res.status_code == 413, path
        assert c.post("/api/runs", content=in_chunks(1000), headers=kind).status_code == 201


# ---------------------------------------------------------------- hostile text


def test_nested_paragraphs_give_their_text_once():
    deep = "<p>word " * 100 + "</p>" * 100
    body = f"<article><body><sec><title>Results</title><list>{deep}</list></sec></body></article>"
    _, blocks = from_jats(body.encode())
    assert blocks[0][1].count("word") == 100
    cell = "<table><tr><td>inner</td></tr></table>"
    body = (
        "<article><body><sec><title>Results</title><table-wrap><table><tr>"
        f"<td>outer {cell}</td></tr></table></table-wrap></sec></body></article>"
    )
    assert from_jats(body.encode())[1][0][1].count("inner") == 1


def test_a_long_word_does_not_stall_the_reference_check():
    start_at = time.perf_counter()
    is_prose("A" * 200_000 + " and four more words")
    is_prose("A-" * 100_000 + " and four more words")
    assert time.perf_counter() - start_at < 1.0
