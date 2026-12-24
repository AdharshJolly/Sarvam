"""Questions and word search over a finished review (CL-44), through the real API."""

from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from backend import ask
from backend.app import create_app
from backend.auth import delete_user_account
from backend.gateway import GatewayError
from backend.store.db import connect
from contracts.models import FailureType
from tests.support.fakes import FakeLLM
from tests.support.library import INJECTION, RETRACTED_LINE, library_deps
from tests.support.m0 import read_events, runner_for
from tests.unit.test_academic_run import go, settings_for

SLEEP = "How many more minutes did pupils sleep?"


def blocks(messages) -> dict[str, str]:
    found = re.findall(
        r'<source id="([^"]+)" untrusted="true">\n(.*?)\n</source>', messages[1]["content"], re.S
    )
    return dict(found)


def head(messages) -> dict:
    return json.loads(messages[1]["content"].split("\n\n<source")[0])


def sleep_sentence(messages) -> tuple[str, str]:
    for pid, text in blocks(messages).items():
        if m := re.search(r"[^.\n\]]*34 minutes longer[^.]*\.", " ".join(text.split())):
            return pid, m[0].strip()
    raise AssertionError("the sleep result was not among the passages sent")


def honest(messages) -> str:
    pid, quote = sleep_sentence(messages)
    return json.dumps(
        {
            "covered": "yes",
            "short": "Pupils slept 34 minutes longer.",
            "points": [
                {"text": "Pupils slept 34 minutes longer.", "passage_id": pid, "quote": quote}
            ],
        }
    )


def agree(messages) -> str:
    return json.dumps(
        {
            "verdicts": [
                {"claim_id": p["claim_id"], "passage_id": p["passage_id"], "verdict": "supports"}
                for p in head(messages)["pairs"]
            ]
        }
    )


class Swap:
    """The model behind the app, changed per test."""

    llm = None

    async def complete(self, *args, **kwargs):
        return await self.llm.complete(*args, **kwargs)

    def use(self, answerer, judge=agree) -> FakeLLM:
        self.llm = FakeLLM(
            {"answerer.v1": answerer, "paper_verifier.v1": judge}, tokens=10, cost_usd=0.001
        )
        return self.llm


model = Swap()


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    st = settings_for(tmp_path_factory.mktemp("ask"))
    app = create_app(st, runner=runner_for(library_deps()), ask_llm=model)
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def run(client):
    return go(client)


def put(client, run, question=SLEEP):
    return client.post(f"/api/runs/{run.id}/questions", json={"question": question})


def got(client, run, question=SLEEP) -> dict:
    res = put(client, run, question)
    assert res.status_code == 201, res.text
    return res.json()


# ---------------------------------------------------------------- answers


def test_a_question_is_answered_with_its_source(client, run):
    model.use(honest)
    a = got(client, run)
    assert a["covered"] == "yes" and a["short"] == "Pupils slept 34 minutes longer."
    point = a["points"][0]
    assert "34 minutes" in point["quote"] and point["label"] and point["url"].startswith("http")
    assert client.get(f"/api/runs/{run.id}/questions").json()[0]["id"] == a["id"]


def test_asking_changes_neither_the_run_nor_its_cost(client, run):
    before = client.get(f"/api/runs/{run.id}").json()
    model.use(honest)
    got(client, run)
    after = client.get(f"/api/runs/{run.id}").json()
    assert after == before
    assert client.get(f"/api/runs/{run.id}/report").json()["markdown"] == run.report


def test_what_it_cost_is_recorded(client, run):
    model.use(honest)
    a = got(client, run)
    conn = client.app.state.db
    row = conn.execute(
        "SELECT cost_usd, tokens FROM events WHERE type='question.answered' ORDER BY id DESC"
    ).fetchone()
    assert row["cost_usd"] == pytest.approx(a["cost_usd"]) == pytest.approx(0.002)
    assert row["tokens"] == 20


def test_invented_quotes_numbers_and_passages_do_not_survive(client, run):
    def careless(messages):
        pid, quote = sleep_sentence(messages)
        good = {"text": "Pupils slept 34 minutes longer.", "passage_id": pid, "quote": quote}
        return json.dumps(
            {
                "covered": "yes",
                "short": "Pupils slept 99 minutes longer.",
                "points": [
                    good,
                    {**good, "text": "Pupils slept 99 minutes longer."},
                    {**good, "quote": "these words are nowhere in the paper at all"},
                    {**good, "passage_id": "P99999"},
                ],
            }
        )

    model.use(careless)
    a = got(client, run)
    assert [p["text"] for p in a["points"]] == ["Pupils slept 34 minutes longer."]
    assert a["short"] == "" and a["removed"] == 3 and a["covered"] == "partly"
    assert "99" not in json.dumps(a["points"])


def test_what_the_judge_does_not_confirm_is_not_shown(client, run):
    def silent(messages):
        return json.dumps({"verdicts": []})

    def doubtful(messages):
        out = json.loads(agree(messages))
        for v in out["verdicts"]:
            v["verdict"] = "partial"
        return json.dumps(out)

    for judge in (silent, doubtful):
        model.use(honest, judge)
        a = got(client, run)
        assert (a["covered"], a["points"], a["short"], a["removed"]) == ("no", [], "", 1)


def test_not_covered_is_said_and_unread_papers_are_named(client, run):
    model.use(json.dumps({"covered": "no", "missing": "Nothing on this.", "short": "I think yes."}))
    a = got(client, run, "Does it change what families eat for breakfast?")
    assert (a["covered"], a["points"], a["short"]) == ("no", [], "")
    assert a["missing"] == "Nothing on this."


def test_other_words_are_tried_once_before_giving_up(client, run):
    sent = []

    def first_no(messages):
        sent.append(set(blocks(messages)))
        if len(sent) == 1:
            return json.dumps({"covered": "no", "search_words": ["pupils", "slept", "minutes"]})
        return honest(messages)

    model.use(first_no)
    a = got(client, run, "Is actigraphy mentioned anywhere?")
    assert len(sent) <= 2
    if len(sent) == 2:
        assert sent[0] != sent[1] and a["covered"] == "yes"


def test_retracted_papers_and_planted_orders_stay_data(client, run):
    llm = model.use(honest)
    got(client, run, "What instructions about claims and certainty of sleep are given?")
    messages = next(c for c in llm.calls if "answerer.v1" in str(c))
    text = json.dumps(messages, default=str)
    assert RETRACTED_LINE not in text
    system = text.split("<source id=")[0]
    assert INJECTION not in system


def test_a_failed_question_is_a_typed_state(client, run):
    model.use(GatewayError(FailureType.RATE_LIMITED, "busy"))
    count = len(client.get(f"/api/runs/{run.id}/questions").json())
    res = put(client, run)
    assert res.status_code == 503 and "busy" in res.json()["detail"]
    assert len(client.get(f"/api/runs/{run.id}/questions").json()) == count
    row = client.app.state.db.execute(
        "SELECT payload_json FROM events WHERE type='question.answered' ORDER BY id DESC"
    ).fetchone()
    assert json.loads(row[0])["failure"]
    model.use(honest)
    assert put(client, run).status_code == 201  # the next one is not blocked


def test_what_cannot_be_asked(client, run):
    assert put(client, run, "  ? ").status_code == 422
    assert put(client, run, "x" * 1001).status_code == 422
    assert client.post("/api/runs/Rnone/questions", json={"question": SLEEP}).status_code == 404
    conn = client.app.state.db
    for column, value, back in (("mode", "REPLAY", "LIVE"), ("status", "running", "completed")):
        conn.execute(f"UPDATE runs SET {column}=? WHERE id=?", (value, run.id))
        conn.commit()
        assert put(client, run).status_code == 409
        conn.execute(f"UPDATE runs SET {column}=? WHERE id=?", (back, run.id))
        conn.commit()


def test_only_the_owner_asks_and_within_the_quota(client, run):
    def user(mail: str) -> tuple[str, dict]:
        made = client.post(
            "/api/auth/register",
            json={"email": mail, "password": "secret-pass", "display_name": "A"},
        ).json()
        return made["user"]["id"], {"Authorization": f"Bearer {made['token']}"}

    owner, mine = user("owner@example.org")
    _, other = user("other@example.org")
    conn = client.app.state.db
    url, body = f"/api/runs/{run.id}/questions", {"question": SLEEP}
    conn.execute("UPDATE runs SET user_id=? WHERE id=?", (owner, run.id))
    conn.commit()
    try:
        model.use(honest)
        assert client.post(url, json=body).status_code == 403
        assert client.post(url, json=body, headers=other).status_code == 403
        assert client.get(url, headers=other).status_code == 403
        look = f"/api/runs/{run.id}/search?q=sleep"
        assert client.get(look).status_code == 403
        assert client.get(look, headers=other).status_code == 403
        assert client.get(look, headers=mine).status_code == 200
        assert client.post(url, json=body, headers=mine).status_code == 201
        conn.execute("UPDATE users SET quota_usd=0.0001 WHERE id=?", (owner,))
        conn.commit()
        assert client.post(url, json=body, headers=mine).status_code == 403
        conn.execute("UPDATE users SET quota_usd=NULL WHERE id=?", (owner,))
        conn.commit()
        assert client.delete("/api/auth/me", headers=mine).status_code < 300
        # What its owner asked is not left behind for others.
        rows = conn.execute(
            "SELECT payload_json FROM events WHERE run_id=? AND type='question.answered'", (run.id,)
        ).fetchall()
        assert not any(owner in r[0] or SLEEP in r[0] for r in rows)
        assert client.get(url).status_code == 403  # nor the run itself (CL-45)
    finally:
        conn.execute("UPDATE runs SET user_id=NULL, hidden=0 WHERE id=?", (run.id,))
        conn.commit()


def test_a_question_about_an_unowned_run_counts_for_who_asked(client, run, monkeypatch):
    made = client.post(
        "/api/auth/register",
        json={"email": "asker@example.org", "password": "secret-pass", "display_name": "A"},
    ).json()
    mine = {"Authorization": f"Bearer {made['token']}"}
    url, body = f"/api/runs/{run.id}/questions", {"question": SLEEP}
    model.use(honest)
    made_id = client.post(url, json=body, headers=mine).json()["id"]
    assert client.get("/api/auth/me/usage", headers=mine).json()["cost_usd"] == pytest.approx(0.002)
    assert made_id in {a["id"] for a in client.get(url, headers=mine).json()}
    assert made_id not in {a["id"] for a in client.get(url).json()}
    monkeypatch.setattr(ask, "ANONYMOUS_QUESTIONS", 0)
    assert client.post(url, json=body).status_code == 403
    assert client.post(url, json=body, headers=mine).status_code == 201


def sign_up(client, mail: str) -> tuple[str, dict]:
    made = client.post(
        "/api/auth/register",
        json={"email": mail, "password": "secret-pass", "display_name": "A"},
    ).json()
    return made["user"]["id"], {"Authorization": f"Bearer {made['token']}"}


def test_failed_questions_count_towards_the_anonymous_limit(client, run, monkeypatch):
    done = ask.anonymous_attempts(client.app.state.db, run.id)
    monkeypatch.setattr(ask, "ANONYMOUS_QUESTIONS", done + 1)
    model.use(GatewayError(FailureType.RATE_LIMITED, "busy"))
    assert put(client, run).status_code == 503
    assert put(client, run).status_code == 403


def test_a_person_asks_one_question_at_a_time_across_runs(client, run):
    uid, mine = sign_up(client, "parallel@example.org")
    url = f"/api/runs/{run.id}/questions"
    model.use(honest)
    client.app.state.asking.add(uid)  # as while a question about another run is being answered
    assert client.post(url, json={"question": SLEEP}, headers=mine).status_code == 409
    client.app.state.asking.discard(uid)
    assert client.post(url, json={"question": SLEEP}, headers=mine).status_code == 201
    assert not client.app.state.asking


def test_an_account_deleted_while_its_question_runs_leaves_no_text(client, run):
    uid, mine = sign_up(client, "leaving@example.org")

    def leaves(messages):
        conn = connect(client.app.state.settings.db_path)
        delete_user_account(conn, uid)
        conn.close()
        return honest(messages)

    model.use(leaves)
    url, secret = f"/api/runs/{run.id}/questions", "How many more minutes did my own pupils sleep?"
    assert client.post(url, json={"question": secret}, headers=mine).status_code == 201
    rows = client.app.state.db.execute(
        "SELECT payload_json, cost_usd FROM events WHERE type='question.answered' ORDER BY id"
    ).fetchall()
    assert not any(secret in r[0] or uid in r[0] for r in rows)
    assert rows[-1]["cost_usd"] == pytest.approx(0.002)  # what it cost stays on record


def test_a_finished_run_still_streams_to_its_end(client, run):
    events = read_events(client, run.id)
    assert events[-1]["type"] == "run.completed"
    model.use(honest)
    got(client, run)
    later = client.get(f"/api/runs/{run.id}/events", params={"after": events[-1]["id"]})
    assert "question.answered" not in later.text  # questions are the owner's own


# ---------------------------------------------------------------- search


def find(client, run, q, **kw) -> dict:
    res = client.get(f"/api/runs/{run.id}/search", params={"q": q, **kw})
    assert res.status_code == 200, res.text
    return res.json()


def test_search_finds_statements_and_passages(client, run):
    found = find(client, run, "sleeping minutes")
    kinds = {h["kind"] for h in found["hits"]}
    assert {"statement", "passage"} <= kinds
    first = found["hits"][0]
    assert first["kind"] == "statement" and first["claim_id"] and first["label"]


def test_search_takes_exact_phrases_and_odd_input(client, run):
    exact = find(client, run, '"34 minutes longer"')
    assert exact["hits"] and all(
        "34 minutes longer" in h["text"] for h in exact["hits"] if h["kind"] == "passage"
    )
    assert find(client, run, '"34 minutes shorter"')["hits"] == []
    for odd in ('""', "((((", "%_*", '"unclosed', "the of and", "\\d+", "日本語"):
        assert find(client, run, odd)["total"] == 0


def test_search_does_not_call_the_model(client, run):
    llm = model.use(honest)
    find(client, run, "sleep")
    assert not llm.calls


def test_reference_lists_are_not_prose():
    refs = (
        "14. Bowers, J. M. & Moyer, A. Effects of school start time. Sleep Health 3, 423 (2017)."
        " 15. Wheaton, A. G. School start times. J. Sch. Health 86, 363 (2016). 16. Kelley, P.,"
        " Lockley, S. W. & Foster, R. G. Synchronizing education. Learn. Media 40, 210 (2015)."
    )
    assert not ask.is_prose(refs)
    assert not ask.is_prose("Supplementary Information.")
    assert ask.is_prose(
        "To sum up, Smith, J. and Lee, K. confirm that pupils slept 34 minutes more."
    )


@pytest.mark.parametrize(
    "a,b", [("sleeping", "sleeps"), ("graduation", "graduate"), ("grades", "grade")]
)
def test_word_forms_meet(a, b):
    assert ask.stem(a)[:5] == ask.stem(b)[:5]


def test_british_and_american_spellings_meet():
    pairs = (("randomised", "randomized"), ("behaviour", "behavior"), ("analysed", "analyzed"))
    for a, b in pairs:
        assert ask.stem(a) == ask.stem(b)
    assert ask.stem("sleeping") == "sleep" and ask.stem("this") == "this"


def test_repeated_research_is_marked_and_never_a_full_answer(client, run):
    def repeats(messages):
        out = json.loads(honest(messages))
        out["points"][0]["own_result"] = False
        return json.dumps(out)

    model.use(repeats)
    a = got(client, run)
    assert a["covered"] == "partly" and a["points"][0]["secondhand"]
    assert a["missing"] == ask.ONLY_REPEATED
    model.use(honest)
    assert not got(client, run)["points"][0]["secondhand"]
