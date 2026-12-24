"""One question or search over all of a person's finished research (CL-47)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend import ask
from backend.app import create_app
from tests.support.library import RESULTS, library_deps
from tests.support.m0 import runner_for
from tests.unit.test_academic_run import go, settings_for
from tests.unit.test_ask import SLEEP, blocks, honest, model, sign_up


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    st = settings_for(tmp_path_factory.mktemp("across"))
    app = create_app(st, runner=runner_for(library_deps()), ask_llm=model)
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def two(client):
    """Two finished reviews of one person that read the same papers."""
    uid, mine = sign_up(client, "two@example.org")
    ids = [go(client).id, go(client).id]
    conn = client.app.state.db
    conn.executemany("UPDATE runs SET user_id=? WHERE id=?", [(uid, i) for i in ids])
    conn.commit()
    return ids, mine


def post(client, headers, question=SLEEP):
    return client.post("/api/questions", json={"question": question}, headers=headers)


def test_an_answer_names_the_review_it_comes_from(client, two):
    ids, mine = two
    llm = model.use(honest)
    a = post(client, mine).json()
    assert a["covered"] == "yes" and a["across"] == 2
    assert a["points"][0]["run_id"] in ids
    texts = list(blocks(next(c for c in llm.calls if "answerer.v1" in str(c))["messages"]).values())
    assert len(texts) == len(set(texts))  # what both reviews stored is sent once
    assert client.get("/api/questions", headers=mine).json()[0]["id"] == a["id"]
    for i in ids:  # it is the person's own, not part of either review
        assert client.get(f"/api/runs/{i}/questions", headers=mine).json() == []


def test_search_covers_every_review_and_repeats_nothing(client, two):
    ids, mine = two
    found = client.get("/api/search", params={"q": "sleep minutes"}, headers=mine).json()
    assert set(found["runs"]) == set(ids)
    passages = [h["text"] for h in found["hits"] if h["kind"] == "passage"]
    assert passages and len(passages) == len(set(passages))
    said = [(h["label"], h["text"]) for h in found["hits"] if h["kind"] == "statement"]
    assert said and len(said) == len(set(said))
    assert all(h["run_id"] in ids for h in found["hits"])


def test_only_ones_own_research_is_searched(client, two):
    _, other = sign_up(client, "nobody@example.org")
    assert client.get("/api/search", params={"q": "sleep"}).status_code == 401
    assert post(client, {}).status_code == 401
    assert client.get("/api/questions").status_code == 401
    got = client.get("/api/search", params={"q": "sleep"}, headers=other).json()
    assert got["hits"] == [] and got["runs"] == {}
    assert post(client, other).status_code == 409
    assert client.get("/api/questions", headers=other).json() == []


def test_a_retraction_one_review_knows_of_counts_in_all(client, two):
    ids, mine = two
    conn = client.app.state.db
    rows = conn.execute(
        "SELECT id, record_json FROM papers WHERE run_id=? AND record_json LIKE ?",
        (ids[0], f"%{RESULTS['trial'][0][:40]}%"),
    ).fetchall()
    assert rows
    for r in rows:
        changed = json.loads(r["record_json"]) | {"retraction": "retracted"}
        conn.execute("UPDATE papers SET record_json=? WHERE id=?", (json.dumps(changed), r["id"]))
    conn.commit()
    try:
        owner = conn.execute("SELECT user_id FROM runs WHERE id=?", (ids[1],)).fetchone()[0]
        runs = ask.finished_runs(conn, owner, shared=False)
        sent = ask.choose_passages(SLEEP, ask.Library(conn, *runs))
        assert sent and not any("34 minutes longer" in p.text for p in sent)
        found = client.get("/api/search", params={"q": '"34 minutes longer"'}, headers=mine).json()
        assert found["hits"] and all("Retracted" in h["note"] for h in found["hits"])
    finally:
        for r in rows:
            conn.execute(
                "UPDATE papers SET record_json=? WHERE id=?", (r["record_json"], r["id"])
            )  # fmt: skip
        conn.commit()


def test_one_paper_has_one_name(client, two):
    ids, _ = two
    conn = client.app.state.db
    runs = [r for r in (ask.repo.get_run(conn, i) for i in ids) if r]
    alone, both = ask.Library(conn, runs[0]), ask.Library(conn, *runs)
    assert {alone.labels[p.id] for p in alone.papers} == set(both.labels.values())


def test_the_quota_and_the_cost_count(client, two):
    _, mine = two
    model.use(honest)
    before = client.get("/api/auth/me/usage", headers=mine).json()["cost_usd"]
    assert post(client, mine).status_code == 201
    after = client.get("/api/auth/me/usage", headers=mine).json()["cost_usd"]
    assert after == pytest.approx(before + 0.002)
    conn = client.app.state.db
    conn.execute("UPDATE users SET quota_usd=0.000001")
    conn.commit()
    assert post(client, mine).status_code == 403
    conn.execute("UPDATE users SET quota_usd=NULL")
    conn.commit()
