"""Adding papers to a finished review (CL-46), through the real API and the offline library."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend import app as app_module
from backend.app import create_app
from backend.gateway import GatewayError
from backend.scholar import grow
from backend.store import repo
from backend.store.events import append_event
from contracts.events import EventType
from contracts.models import FailureType
from tests.support.library import (
    FILLER,
    RESULTS,
    RETRACTED_LINE,
    library_deps,
    rec,
)
from tests.support.m0 import read_events, runner_for, wait_for_status
from tests.support.pdf import make_pdf
from tests.unit.test_academic_run import go, settings_for

LATE = RESULTS["attendance"][1]
NEW_TITLE = "Two years of later school mornings and the sleep of pupils"
NEW_LINE = RESULTS["trial"][1]


def pdf(title: str, line: str, extra: str = "") -> bytes:
    filler = [FILLER[:88], FILLER[88:178]]
    half = len(line) // 2 + line[len(line) // 2 :].index(" ")
    return make_pdf(
        [
            [title, extra or "Ana Nowak", "Abstract", "We followed pupils.", *filler * 9],
            ["Methods", "In all, 480 pupils took part in the study.", *filler * 16],
            ["Results", line[:half], line[half + 1 :], *filler * 14],
        ]
    )


class Setup:
    """One finished review per test, with a model and a library the test can change."""

    def __init__(self, tmp_path, *, limit: int = 0):
        self.deps = library_deps()
        self.settings = settings_for(tmp_path)
        self.grow_deps = library_deps()

        async def grower(run_id, growth, settings, handle):
            await grow.run_growth(
                run_id, growth, settings=settings, handle=handle, deps=self.grow_deps
            )

        self.app = create_app(self.settings, runner=runner_for(self.deps), grower=grower)

    def __enter__(self):
        self.c = TestClient(self.app).__enter__()
        self.run = go(self.c)
        self.id = self.run.id
        return self

    def __exit__(self, *exc):
        self.c.__exit__(*exc)

    def add(self, expect=202, **kw):
        res = self.c.post(f"/api/runs/{self.id}/papers", json=kw)
        assert res.status_code == expect, res.text
        return self.done() if expect == 202 else res.json()["detail"]

    def upload(self, data: bytes, expect=202, **params):
        res = self.c.post(f"/api/runs/{self.id}/papers/file", content=data, params=params)
        assert res.status_code == expect, res.text
        return self.done() if expect == 202 else res.json()["detail"]

    def done(self) -> dict:
        end = wait_for_status(self.c, self.id, timeout=60)
        assert end["run"]["status"] == "completed"
        return self.events("papers.read")[-1]["payload"]

    def events(self, kind: str | None = None) -> list[dict]:
        return [e for e in read_events(self.c, self.id) if kind in (None, e["type"])]

    def state(self) -> dict:
        return self.c.get(f"/api/runs/{self.id}/state").json()

    def report(self) -> dict:
        return self.c.get(f"/api/runs/{self.id}/report").json()

    def paper(self, words: str) -> dict:
        papers = self.state()["review"]["papers"]
        return next(p for p in papers if words.lower() in p["title"].lower())


@pytest.fixture
def s(tmp_path):
    with Setup(tmp_path) as setup:
        yield setup


def leave_unread(s, words: str) -> str:
    """Put a paper the run read back among those it only found."""
    p = s.paper(words)
    conn = s.app.state.db
    record = json.loads(
        conn.execute("SELECT record_json FROM papers WHERE id=?", (p["id"],)).fetchone()[0]
    )
    record |= {"read_depth": "not_read", "screening": "relevant", "card": None}
    conn.execute(
        "UPDATE papers SET source_id=NULL, record_json=? WHERE id=?", (json.dumps(record), p["id"])
    )
    its = "WHERE passage_id IN (SELECT id FROM passages WHERE source_id=?)"
    for sql in (
        f"DELETE FROM evidence_links {its}",
        f"DELETE FROM claims {its}",
        "DELETE FROM passages WHERE source_id=?",
        "DELETE FROM sources WHERE id=?",
    ):
        conn.execute(sql, (p["source_id"],))
    conn.commit()
    return p["id"]


# ---------------------------------------------------------------- reading more


def test_a_paper_that_was_only_found_is_read_and_the_review_written_again(s):
    pid = leave_unread(s, "forty schools")
    cost = s.c.get(f"/api/runs/{s.id}").json()["usage"]
    out = s.add(paper_ids=[pid])
    assert out["read"] == 1 and out["failure"] is None and out["report_version"] == 2
    paper = s.paper("forty schools")
    assert (paper["read_depth"], paper["screening"]) == ("full_text", "included")
    report = s.report()
    assert (
        report["version"] == 2 and "no significant difference in final exam" in report["markdown"]
    )
    after = s.c.get(f"/api/runs/{s.id}").json()["usage"]
    assert after["cost_usd"] > cost["cost_usd"] and after["searches"] == cost["searches"]
    assert after["llm_calls"] > cost["llm_calls"]


def test_every_new_claim_is_quoted_and_judged(s):
    before = {c["id"] for c in s.state()["claims"]}
    s.add(paper_ids=[leave_unread(s, "forty schools")])
    new = [c for c in s.state()["claims"] if c["id"] not in before]
    assert new and all(c["quote_verified"] and c["status"] != "pending" for c in new)
    for c in new:
        got = s.c.get(f"/api/runs/{s.id}/claims/{c['id']}").json()
        assert c["quote"] in " ".join(got["passage"]["text"].split())


def test_a_paper_can_be_added_by_its_link(s):
    lib = s.grow_deps.scholar.papers
    new = rec(
        40, NEW_TITLE, "Nowak", abstract=f"{NEW_LINE} {FILLER * 2}", pmcid=None,
        openalex_id="W9040",
    )  # fmt: skip
    lib["new"] = new
    out = s.add(links=["https://doi.org/10.5555/paper40"])
    assert out["read"] == 1 and out["papers"][0]["title"] == NEW_TITLE
    paper = s.paper(NEW_TITLE)
    assert paper["found_by"] == "reader" and paper["read_depth"] == "abstract_only"
    assert "Nowak" in s.report()["markdown"]
    # The same link again: it is known, and nothing is read or rewritten.
    out = s.add(links=["https://doi.org/10.5555/paper40"])
    assert out["read"] == 0 and "Already read" in out["papers"][0]["note"]
    assert s.report()["version"] == 2


def test_a_retracted_paper_cannot_be_added(s):
    pid = s.paper("Two extra hours")["id"]
    assert "retracted" in s.add(expect=422, paper_ids=[pid])
    out = s.add(links=["https://doi.org/10.5555/paper8"])
    assert out["read"] == 0 and "Retracted" in out["papers"][0]["note"]
    assert RETRACTED_LINE not in s.report()["markdown"] and s.report()["version"] == 1


def test_an_unreadable_page_is_said_and_changes_nothing(s):
    out = s.add(links=["https://nowhere.example/paper"])
    assert out["read"] == 0 and "No open text" in out["papers"][0]["note"]
    assert s.report()["version"] == 1 and s.state()["run"]["status"] == "completed"


# ---------------------------------------------------------------- files


def test_a_file_is_read_as_a_new_paper(s):
    out = s.upload(pdf(NEW_TITLE, NEW_LINE), name="nowak.pdf")
    assert out["read"] == 1 and out["papers"][0]["title"] == NEW_TITLE
    paper = s.paper(NEW_TITLE)
    assert paper["text_from"] == "your file" and paper["url"] == ""
    assert "Read from a file added by the reader." in s.report()["markdown"]
    for name in ("review.docx", "references.bib", "references.ris", "papers.csv", "evidence.csv"):
        assert s.run.file(name).status_code == 200
    # Again: recognised by its title.
    out = s.upload(pdf(NEW_TITLE, NEW_LINE))
    assert out["read"] == 0 and "Already read" in out["papers"][0]["note"]


def test_the_full_text_of_a_paper_known_by_its_abstract(s):
    paper = s.paper("Absence from class")
    assert paper["read_depth"] == "abstract_only"
    old = {c["id"]: c for c in s.state()["claims"]}
    line = "Absence fell by 12 percent among older pupils in the second year."
    s.grow_deps.llm.script["paper_reader.v1"] = [reading(line, "D2S2")]
    out = s.upload(pdf(paper["title"], line), paper_id=paper["id"])
    assert out["read"] == 1
    now = s.paper("Absence from class")
    assert now["read_depth"] == "full_text" and now["source_id"] == paper["source_id"]
    claims = {c["id"]: c for c in s.state()["claims"]}
    assert old.keys() <= claims.keys()  # what was quoted from the abstract still stands
    new = [c for i, c in claims.items() if i not in old]
    assert [c["quote"] for c in new] == [line]
    got = s.c.get(f"/api/runs/{s.id}/claims/{new[0]['id']}").json()
    text = (s.settings.artifact_dir / s.id / f"{now['source_id']}.txt").read_text(encoding="utf8")
    p = got["passage"]
    assert text[p["char_start"] : p["char_end"]] == p["text"]
    assert "already been read" in s.upload(
        pdf(paper["title"], line), expect=422, paper_id=paper["id"]
    )


def reading(line: str, slot: str):
    def read(messages):
        found = [
            (pid, text)
            for pid, text in blocks_of(messages).items()
            if line in " ".join(text.split())
        ]
        claims = [
            {"slot_id": slot, "text": line, "quote": line, "passage_id": pid, "stance": "for",
             "own_result": True}
            for pid, _ in found
        ]  # fmt: skip
        return json.dumps({"design": "cohort", "card": {}, "claims": claims})

    return read


def blocks_of(messages):
    from tests.support.library import _blocks

    return _blocks(messages)


def test_a_file_is_matched_by_the_identifier_printed_in_it(s):
    s.grow_deps.scholar.papers["new"] = rec(41, NEW_TITLE, "Nowak", abstract="Short.")
    s.upload(pdf(NEW_TITLE, NEW_LINE, extra="https://doi.org/10.5555/paper41"))
    assert s.paper(NEW_TITLE)["authors"][0] == "Nowak, Ana"


def test_an_identifier_of_another_paper_is_not_believed(s):
    s.upload(pdf(NEW_TITLE, NEW_LINE, extra="See also https://doi.org/10.5555/paper13"))
    assert s.paper(NEW_TITLE)["doi"] is None


def test_files_that_are_refused(s):
    pid = s.paper("Absence from class")["id"]
    assert "Only PDF" in s.upload(b"MZ not a pdf", expect=422)
    assert "could not be read" in s.upload(b"%PDF-1.4 broken", expect=422)
    assert "No text" in s.upload(make_pdf([["scan"]]), expect=422)
    assert "does not look like" in s.upload(pdf(NEW_TITLE, NEW_LINE), expect=422, paper_id=pid)
    assert "does not know" in s.upload(pdf(NEW_TITLE, NEW_LINE), expect=422, paper_id="W999")
    assert "larger" in s.upload(b"%PDF-" + b"x" * (25 * 1024 * 1024), expect=413)
    assert s.events("papers.added") == [] and s.state()["run"]["status"] == "completed"


# ---------------------------------------------------------------- failures


@pytest.mark.parametrize("role", ["paper_reader.v1", "paper_verifier.v1", "paper_writer.v1"])
def test_a_model_outage_leaves_the_review_as_it_was(s, role):
    pid = leave_unread(s, "forty schools")
    first = s.report()
    script = s.grow_deps.llm.script
    good, script[role] = script[role], [GatewayError(FailureType.BLOCKED, "the model is away")]
    out = s.add(paper_ids=[pid])
    assert out["failure"] and "away" in out["message"]
    assert s.report() == first
    end = s.events()[-1]
    assert end["type"] == "run.completed"
    # Trying again finishes what was begun, without fetching the paper a second time.
    script[role] = good
    fetched = len(s.events("source.fetched"))
    out = s.add()
    assert out["failure"] is None and out["report_version"] == 2
    assert len(s.events("source.fetched")) == fetched
    assert "no significant difference in final exam" in s.report()["markdown"]


def test_stopping_keeps_the_earlier_review(s):
    def stop_now(messages):
        s.c.app.state.runs[s.id].stop_event.set()
        return good(messages)

    pid = leave_unread(s, "forty schools")
    script = s.grow_deps.llm.script
    good = script["paper_reader.v1"][0]
    script["paper_reader.v1"] = [stop_now]
    out = s.add(paper_ids=[pid])
    assert out["failure"] == "BLOCKED" and "stopped" in out["message"]
    assert s.report()["version"] == 1
    assert "BLOCKED" not in out["message"]


def test_a_crash_is_a_typed_state(s, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(grow, "run_fetch", broken)
    out = s.add(paper_ids=[leave_unread(s, "forty schools")])
    assert out["failure"] == "STEP_FAILED" and s.report()["version"] == 1


def test_a_restart_in_the_middle_leaves_a_finished_review(tmp_path):
    with Setup(tmp_path) as s:
        rid = s.id
        conn = s.app.state.db
        conn.execute("UPDATE runs SET status='running' WHERE id=?", (rid,))
        append_event(conn, rid, EventType.PAPERS_ADDED, payload={"titles": ["A"]})
    with TestClient(create_app(s.settings)) as c:
        assert c.get(f"/api/runs/{rid}").json()["run"]["status"] == "completed"
        last = [e["type"] for e in read_events(c, rid)][-2:]
        assert last == ["papers.read", "run.completed"]


# ---------------------------------------------------------------- the rules around it


def test_what_cannot_be_extended(s):
    assert "Choose a paper" in s.add(expect=422)
    assert "not a web address" in s.add(expect=422, links=["ftp://x.example/a"])
    s.add(expect=422, links=["https://a.example/x"] * 6)
    conn = s.app.state.db
    for column, value, back in (
        ("mode", "REPLAY", "LIVE"),
        ("status", "running", "completed"),
        ("status", "failed", "completed"),
        ("research_type", "market", "academic"),
    ):
        conn.execute(f"UPDATE runs SET {column}=? WHERE id=?", (value, s.id))
        conn.commit()
        s.add(expect=409, links=["https://a.example/x"])
        conn.execute(f"UPDATE runs SET {column}=? WHERE id=?", (back, s.id))
        conn.commit()
    s.app.state.asking.add(s.id)
    s.add(expect=409, links=["https://a.example/x"])
    s.app.state.asking.clear()
    assert s.events("papers.added") == []


def test_only_the_owner_extends_and_within_the_quota(s):
    made = s.c.post(
        "/api/auth/register",
        json={"email": "o@example.org", "password": "secret-pass", "display_name": "A"},
    ).json()
    mine = {"Authorization": f"Bearer {made['token']}"}
    conn = s.app.state.db
    conn.execute("UPDATE runs SET user_id=? WHERE id=?", (made["user"]["id"], s.id))
    conn.execute("UPDATE users SET quota_usd=0.000001")
    conn.commit()
    url, body_ = f"/api/runs/{s.id}/papers", {"links": ["https://a.example/x"]}
    assert s.c.post(url, json=body_).status_code == 403
    assert s.c.post(f"{url}/file", content=b"%PDF-").status_code == 403
    assert s.c.post(url, json=body_, headers=mine).status_code == 403


@pytest.mark.parametrize("change", ["quota", "slot", "owner"])
def test_limits_reached_during_an_upload_still_count(s, monkeypatch, change):
    made = s.c.post(
        "/api/auth/register",
        json={"email": "slow@example.org", "password": "secret-pass", "display_name": "A"},
    ).json()
    mine, uid = {"Authorization": f"Bearer {made['token']}"}, made["user"]["id"]
    conn = s.app.state.db
    conn.execute("UPDATE runs SET user_id=? WHERE id=?", (uid, s.id))
    conn.execute("UPDATE users SET quota_usd=100")
    conn.commit()
    parse = app_module.clean_pdf_isolated

    async def meanwhile(*args):
        if change == "quota":
            conn.execute("UPDATE users SET quota_usd=0.000001")
        elif change == "owner":
            conn.execute("UPDATE runs SET user_id=NULL, hidden=1 WHERE id=?", (s.id,))
        else:
            row = dict(conn.execute("SELECT * FROM runs WHERE id=?", (s.id,)).fetchone())
            row |= {"id": "Rother", "status": "running"}
            marks = ",".join("?" * len(row))
            conn.execute(f"INSERT INTO runs ({','.join(row)}) VALUES ({marks})", [*row.values()])
        conn.commit()
        return await parse(*args)

    monkeypatch.setattr(app_module, "clean_pdf_isolated", meanwhile)
    res = s.c.post(f"/api/runs/{s.id}/papers/file", content=pdf(NEW_TITLE, NEW_LINE), headers=mine)
    assert res.status_code in (403, 404, 409), res.text
    added = "SELECT COUNT(*) FROM events WHERE type='papers.added'"
    assert conn.execute(added).fetchone()[0] == 0


def test_the_event_stream_goes_on_to_the_new_end(s):
    s.add(paper_ids=[leave_unread(s, "forty schools")])
    kinds = [e["type"] for e in s.events()]
    assert kinds.count("run.completed") == 1 and kinds[-1] == "run.completed"
    assert "papers.added" in kinds and kinds[-2] == "papers.read"


def test_time_between_the_run_and_the_new_paper_is_not_working_time(tmp_path):
    with Setup(tmp_path) as s:
        s.add(paper_ids=[leave_unread(s, "forty schools")])
        conn = s.app.state.db
        cut = conn.execute("SELECT id FROM events WHERE type='papers.added'").fetchone()[0]
        conn.execute("UPDATE events SET ts='2020' || substr(ts, 5) WHERE id < ?", (cut,))
        conn.commit()
        assert repo.build_usage(conn, s.id).elapsed_seconds < 600


def test_review_can_still_be_asked_after_it_grew(s):
    s.add(paper_ids=[leave_unread(s, "forty schools")])
    got = s.c.get(f"/api/runs/{s.id}/search", params={"q": "significant difference exam"}).json()
    assert any("no significant difference" in h["text"] for h in got["hits"])


def test_title_and_identifier_reading():
    text = "Journal of X\nSchool start times\nand sleep of pupils\n10.5555/abc.1). More"
    assert grow.title_at_top("School start times and sleep of pupils", text)
    assert not grow.title_at_top("Sleep", text)
    assert grow._identifier(text) == "https://doi.org/10.5555/abc.1"
    assert grow._identifier("arXiv:2101.00001v2 [cs]") == "https://arxiv.org/abs/2101.00001"
    assert grow._identifier("no identifier here") is None
