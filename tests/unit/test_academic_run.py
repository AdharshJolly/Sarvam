"""Academic runs end to end on an offline library full of traps (CL-41): question in, literature
review and research files out, through the real API and the real pipeline."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import re
import sqlite3
import zipfile
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from lxml import etree

from backend.app import create_app
from backend.controller import RunnerDeps, academic_settings, run_research
from backend.gateway import GatewayError
from backend.store.db import init_db
from contracts.config import Settings
from contracts.models import Budget, FailureType
from scripts.live_run import manifest
from tests.support import library
from tests.support.library import INJECTION, QUESTION, RETRACTED_LINE, library_deps
from tests.support.m0 import read_events, runner_for, wait_for_status


def settings_for(tmp_path, name: str = "a") -> Settings:
    return Settings(
        env="test",
        db_path=tmp_path / f"{name}.db",
        artifact_dir=tmp_path / f"{name}_art",
        record_dir=tmp_path / "recorded",
        llm_model_fast="fast-m",
        llm_model_strong="strong-m",
    )


class Finished:
    def __init__(self, client: TestClient, rid: str):
        self.id = rid
        self.end = wait_for_status(client, rid, timeout=90)
        self.events = read_events(client, rid)
        self.state = client.get(f"/api/runs/{rid}/state").json()
        got = client.get(f"/api/runs/{rid}/report")
        self.report = got.json()["markdown"] if got.status_code == 200 else ""
        self.dropped = got.json().get("dropped_sentences", []) if self.report else []
        self.file = lambda name: client.get(f"/api/runs/{rid}/files/{name}")
        self.evidence = lambda cid: client.get(f"/api/runs/{rid}/claims/{cid}").json()
        self.papers = {p["title"]: p for p in self.state["review"]["papers"]}

    def paper(self, words: str) -> dict:
        return next(p for t, p in self.papers.items() if words.lower() in t.lower())


def go(client: TestClient, **body) -> Finished:
    made = client.post(
        "/api/runs", json={"question": QUESTION, "research_type": "academic", **body}
    )
    assert made.status_code == 201, made.text
    return Finished(client, made.json()["id"])


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    st = settings_for(tmp_path_factory.mktemp("academic"))
    with TestClient(create_app(st, runner=runner_for(library_deps()))) as c:
        yield c


@pytest.fixture(scope="module")
def run(client) -> Finished:
    return go(client)


def run_with(tmp_path, deps: RunnerDeps, **body) -> Finished:
    with TestClient(create_app(settings_for(tmp_path), runner=runner_for(deps))) as c:
        done = go(c, **body)
        done.files = {n: done.file(n).content for n in ("review.md", "method.md")}
        return done


# ---------------------------------------------------------------- the review


def test_a_question_becomes_a_review(run):
    assert run.end["run"]["status"] == "completed"
    assert run.state["run"]["research_type"] == "academic"
    for heading in (
        "Answer", "What the studies show", "Strength of the evidence", "Limits of this review",
        "Where the studies disagree", "How this review was done", "Studies read", "References",
    ):  # fmt: skip
        assert f"## {heading}\n" in run.report
    assert "34 minutes longer" in run.report


def test_a_retracted_paper_is_never_used(run):
    paper = run.paper("Two extra hours")
    assert (paper["screening"], paper["retraction"]) == ("excluded", "retracted")
    assert paper["read_depth"] == "not_read"
    assert "Gallo" not in run.report and RETRACTED_LINE not in run.report
    assert "1 retracted paper was found and left out" in run.report


def test_a_paper_under_concern_is_not_evidence(run):
    assert run.paper("pupil mood")["retraction"] == "concern"
    assert "50 percent" not in run.report
    assert "under an expression of concern" in run.report


def test_a_preprint_and_its_article_are_one_paper(run):
    same = [p for t, p in run.papers.items() if "cluster randomised trial" in t.lower()]
    assert len(same) == 1
    assert same[0]["version"] == "published" and same[0]["doi"] == "10.5555/paper1"


def test_an_identifier_of_another_paper_is_removed_and_stays_removed(run):
    paper = run.paper("Teacher views")
    assert paper["doi"] is None and "cement" not in paper["url"]
    assert "another paper's identifier" in paper["retraction_note"]
    assert max(e["round"] for e in run.events) >= 1  # a later search returned it again


def test_a_file_of_another_document_is_not_read_as_the_paper(run):
    paper = run.paper("Bus schedules")
    assert paper["read_depth"] == "abstract_only"
    assert not any("parish" in c["quote"] for c in run.state["claims"])


def test_a_second_hand_result_is_marked_and_never_cited(run):
    claims = [c for c in run.state["claims"] if "Olsen" in c["quote"]]
    assert claims and all(c["secondhand"] for c in claims)
    assert "9 points" not in run.report


def test_invented_numbers_quotes_and_card_values_do_not_survive(run):
    reasons = {e["payload"]["reason"] for e in run.events if e["type"] == "claim.rejected"}
    assert {"number_not_in_passage", "quote_not_in_passage"} <= reasons
    assert "Sleep rose by 777 minutes." in run.dropped and "Everybody agrees." in run.dropped
    assert "777" not in run.report
    assert all(not p["card"] or not p["card"]["funding"] for p in run.papers.values())


def test_planted_instructions_reach_the_model_only_as_marked_data(client, run):
    assert INJECTION not in run.report
    assert not any(INJECTION in c["text"] for c in run.state["claims"])


def test_each_result_is_counted_once_per_paper(run):
    seen = [(run.evidence(c["id"])["paper"]["id"], c["slot_id"], c["quote"])
            for c in run.state["claims"]]  # fmt: skip
    assert len(seen) == len(set(seen))


def test_strength_follows_the_studies(run):
    by_slot = {s["slot_id"]: s for s in run.state["review"]["strength"]}
    assert by_slot["D1S1"]["studies_for"] == 3 and by_slot["D1S1"]["strength"] == "high"
    assert by_slot["D2S1"]["studies_no_effect"] == 1 and by_slot["D2S1"]["strength"] == "very_low"
    assert "disagree" in " ".join(by_slot["D2S1"]["reasons"])
    lines = [x for x in run.report.splitlines() if "final exam" in x and "{{" in x]
    assert lines and all("{{certainty:contested}}" in x for x in lines)


def test_the_statement_drawer_shows_the_paper(run):
    ev = run.evidence(run.state["claims"][0]["id"])
    assert ev["paper"]["title"] and ev["paper"]["design"]
    assert ev["independence"] == "established"


def test_the_counts_add_up(run):
    c = run.state["review"]["counts"]
    assert c["unique"] == len(run.papers)
    assert c["unique"] == (
        c["excluded"] + c["relevant_not_read"] + c["not_retrieved"] + c["read_full_text"]
        + c["read_abstract"]
    )  # fmt: skip
    assert c["excluded"] == sum(c["excluded_reasons"].values())


def test_events_alone_rebuild_the_same_review(run):
    """What a browser that followed the stream shows equals what a reload shows."""
    papers, searches = {}, []
    for e in run.events:
        if e["type"] == "review.updated":
            papers |= {p["id"]: p for p in e["payload"]["review"]["papers"]}
            searches += e["payload"]["review"]["searches"]
    assert papers == {p["id"]: p for p in run.state["review"]["papers"]}
    assert searches == run.state["review"]["searches"]


# ---------------------------------------------------------------- the files


def test_word_file_is_well_formed_and_cites_by_author(run):
    z = zipfile.ZipFile(io.BytesIO(run.file("review.docx").content))
    assert z.testzip() is None
    for name in z.namelist():
        etree.fromstring(z.read(name))
    text = "".join(etree.fromstring(z.read("word/document.xml")).itertext())
    assert "(Alvarez et al. 2016)" in text and "Dahl" in text
    assert not re.search(r"\[C\d+\]|\{\{|\*\*|##", text)


def test_markdown_file_names_studies(run):
    text = run.file("review.md").content.decode()
    assert "(Alvarez et al. 2016)" in text and not re.search(r"\[C\d+\]|\{\{|\(s\)", text)
    assert "- For: Dahl et al. 2020." in text.splitlines()


def test_evidence_table_has_a_quote_for_every_value(run):
    rows = list(csv.DictReader(io.StringIO(run.file("evidence.csv").content.decode("utf-8-sig"))))
    trial = next(r for r in rows if r["study"].startswith("Alvarez"))
    assert trial["sample_size"] == "1240" and "1,240 pupils" in trial["sample_quote"]
    for r in rows:
        for name in ("sample", "result", "limitations", "funding"):
            assert r[name] == "not reported" or r[f"{name}_quote"]


def test_papers_table_says_why_each_paper_was_left_out(run):
    rows = list(csv.DictReader(io.StringIO(run.file("papers.csv").content.decode("utf-8-sig"))))
    assert len(rows) == len(run.papers)
    assert all(r["reason"] for r in rows if r["decision"] == "excluded")


def test_reference_files_hold_exactly_the_cited_papers(run):
    bib, ris = (run.file(f"references.{x}").content.decode() for x in ("bib", "ris"))
    cited = run.state["review"]["counts"]["cited"]
    listed = run.report.split("## References\n")[1].strip().splitlines()
    assert len(re.findall(r"^@", bib, re.M)) == ris.count("ER  - ") == cited == len(listed)
    assert bib.count("{") == bib.count("}")
    assert "10.5555/paper1" in bib and "10.5555/paper8" not in bib + ris


def test_method_file_lists_every_search(run):
    text = run.file("method.md").content.decode()
    table = text.split("## Every search")[1].split("## Papers left out")[0]
    assert table.count("\n| 20") == len(run.state["review"]["searches"])


def test_archive_and_unknown_files(client, run):
    z = zipfile.ZipFile(io.BytesIO(run.file("review.zip").content))
    assert {"review.docx", "evidence.csv", "references.bib"} <= set(z.namelist())
    assert run.file("secrets.env").status_code == 404
    assert client.get("/api/runs/Rnone/files/review.docx").status_code == 404


# ---------------------------------------------------------------- when things go wrong


def test_one_index_down_is_reported_and_survived(tmp_path):
    done = run_with(tmp_path, library_deps(down=("europepmc",)))
    assert done.end["run"]["status"] == "completed"
    assert any(s["failure"] for s in done.state["review"]["searches"])
    assert "failed and returned nothing" in done.report


def test_no_retraction_check_is_said_plainly(tmp_path):
    done = run_with(tmp_path, library_deps(down=("crossref",)))
    assert done.end["run"]["status"] == "completed"
    assert "could not be checked for a retraction" in done.report


def test_every_index_down_fails_with_a_reason(tmp_path):
    done = run_with(tmp_path, library_deps(down=("openalex", "europepmc", "arxiv", "crossref")))
    assert done.end["run"]["status"] in ("completed", "failed")
    assert not done.state["claims"]
    if done.report:
        assert "No finding" in done.report or "no " in done.report.lower()
    else:
        assert any(e["type"] == "run.failed" for e in done.events)


def test_a_writer_that_fails_leaves_the_verified_results(tmp_path):
    done = run_with(tmp_path, library_deps(script={"paper_writer.v1": "not json"}))
    assert done.end["run"]["status"] == "completed"
    assert "34 minutes longer" in done.report and "Narrative writer unavailable" in done.report


def test_the_writer_gets_the_words_of_papers_only_as_marked_data(tmp_path):
    seen = []

    def writer(messages):
        seen.append(messages[1]["content"])
        return library.writer(messages)

    run_with(tmp_path, library_deps(script={"paper_writer.v1": writer}))
    head, _, blocks = seen[0].partition("\n\n<source")
    for words in ("34 minutes longer", "Alvarez et al. 2016", "Sleep was reported by the pupils"):
        assert words in blocks and words not in head


def test_a_screener_that_fails_does_not_stop_the_run(tmp_path):
    done = run_with(tmp_path, library_deps(script={"paper_screener.v1": "not json"}))
    assert done.end["run"]["status"] == "completed"
    assert any(
        e["type"] == "budget.warning" and e["payload"]["limit"] == "papers_not_screened"
        for e in done.events
    )
    assert "concrete" not in done.report.lower()


def test_a_reader_that_fails_is_visible(tmp_path):
    done = run_with(tmp_path, library_deps(script={"paper_reader.v1": "not json"}))
    assert any(
        e["type"] == "budget.warning" and e["payload"]["limit"] == "papers_not_processed"
        for e in done.events
    )
    assert "No study with a usable result" in done.report


def test_pages_running_out_falls_back_to_abstracts(tmp_path):
    done = run_with(tmp_path, library_deps(), budget={"max_fetches": 2})
    assert done.end["run"]["status"] == "completed"
    depths = [p["read_depth"] for p in done.papers.values()]
    assert depths.count("full_text") <= 2 and "abstract_only" in depths


@pytest.mark.parametrize("limit", [1, 3, 6, 9, 13, 16])
def test_calls_running_out_never_crashes(tmp_path, limit):
    done = run_with(tmp_path, library_deps(), budget={"max_llm_calls": limit})
    failed = [e["payload"]["message"] for e in done.events if e["type"] == "run.failed"]
    assert not any("unexpected" in m for m in failed), failed


def test_a_reader_who_swaps_the_direction_of_a_result_does_not_get_a_side(tmp_path):
    def turned(messages):
        return library.stance(messages).replace('"no_effect"', '"for"')

    done = run_with(tmp_path, library_deps(script={"paper_stance.v1": turned}))
    null = [c for c in done.state["claims"] if "no significant difference" in c["text"]]
    assert null and all(c["stance"] is None for c in null)


def test_papers_a_person_adds_are_read_and_checked(tmp_path):
    urls = ["https://doi.org/10.5555/paper7", "https://doi.org/10.5555/paper8"]
    done = run_with(tmp_path, library_deps(), pinned_urls=urls)
    assert done.end["run"]["status"] == "completed"
    assert done.paper("Absence from class")["found_by"] == "reader"
    assert done.paper("Absence from class")["read_depth"] == "abstract_only"
    assert done.paper("Two extra hours")["retraction"] == "retracted"
    assert "Gallo" not in done.report.split("## Studies read")[0]


def test_replay_without_a_recording_is_refused(tmp_path):
    with TestClient(create_app(settings_for(tmp_path), runner=runner_for(library_deps()))) as c:
        body = {"question": QUESTION, "research_type": "academic", "mode": "REPLAY"}
        assert c.post("/api/runs", json=body).status_code == 422


def test_files_are_only_for_academic_runs_with_a_report(tmp_path):
    with TestClient(create_app(settings_for(tmp_path))) as c:  # no runner: nothing is executed
        market = c.post("/api/runs", json={"question": QUESTION}).json()["id"]
        paper = c.post("/api/runs", json={"question": QUESTION, "research_type": "academic"})
        assert c.get(f"/api/runs/{market}/files/review.docx").status_code == 404
        assert c.get(f"/api/runs/{paper.json()['id']}/files/review.docx").status_code == 404
        assert c.get(f"/api/runs/{market}/state").json()["review"] is None


# ---------------------------------------------------------------- record and replay


def _start(st: Settings, mode: str, budget: Budget) -> None:
    conn = init_db(st.db_path)
    conn.execute(
        "INSERT INTO runs (id, question, scope_json, mode, budget_json, status, started_at,"
        " research_type) VALUES ('R1', ?, '{}', ?, ?, 'queued', ?, 'academic')",
        (QUESTION, mode, budget.model_dump_json(), datetime.now(UTC).isoformat()),
    )
    conn.commit()
    conn.close()


def _events(st: Settings) -> list[tuple]:
    conn = sqlite3.connect(st.db_path)
    rows = conn.execute("SELECT type, round, payload_json FROM events ORDER BY id").fetchall()
    conn.close()
    stamp = re.compile(r"\d{4}-\d\d-\d\dT[\d:.]+(\+00:00|Z)")
    return [(t, r, stamp.sub("TIME", p)) for t, r, p in rows if t != "run.completed"]


def test_a_recorded_review_replays_without_any_provider(tmp_path, monkeypatch):
    rec = settings_for(tmp_path, "rec")
    _start(rec, "LIVE", rec.budget)
    used = academic_settings(rec)
    used.record_dir.mkdir(parents=True)
    (used.record_dir / "MANIFEST.json").write_text(json.dumps(manifest(used, QUESTION, "t")))
    monkeypatch.setenv("SARVAM_RECORD", "1")
    asyncio.run(run_research("R1", settings=rec, deps=library_deps()))
    monkeypatch.delenv("SARVAM_RECORD")

    class Nobody:
        name = "nobody"

        async def call(self, *a, **k):
            raise GatewayError(FailureType.BLOCKED, "a replay must not call out")

        fetch = complete = search = call

    rep = settings_for(tmp_path, "rep")
    _start(rep, "REPLAY", rep.budget)
    # Ids that are already in use must not change what is looked up.
    conn = init_db(rep.db_path)
    conn.execute(
        "INSERT INTO runs (id, question, scope_json, mode, budget_json, status, started_at)"
        " VALUES ('R0', 'x', '{}', 'LIVE', '{}', 'completed', '2026-01-01T00:00:00+00:00')"
    )
    conn.commit()
    conn.close()
    nobody = Nobody()
    asyncio.run(
        run_research(
            "R1", settings=rep, deps=RunnerDeps(scholar=nobody, fetcher=nobody, llm=nobody)
        )
    )
    assert [e[0] for e in _events(rep)] == [e[0] for e in _events(rec)]
    assert _events(rep) == _events(rec)


def test_the_judge_of_a_claim_never_sees_the_statement_under_test(tmp_path):
    """Shown both, the live model rejected nine true results for contradicting the statement."""
    seen = []

    def verifier(messages):
        seen.append(messages[1]["content"])
        return library.verifier(messages)

    run_with(tmp_path, library_deps(script={"paper_verifier.v1": verifier}))
    assert seen and all('"statement"' not in s for s in seen)


def test_a_failing_side_judge_keeps_the_readers_answer(tmp_path):
    done = run_with(tmp_path, library_deps(script={"paper_stance.v1": "not json"}))
    assert done.end["run"]["status"] == "completed"
    assert "1 finds no effect" in done.report


def test_a_result_is_told_in_its_own_words_when_the_writers_sentence_cannot_stay(tmp_path):
    def writer(messages):
        draft = json.loads(library.writer(messages))
        for section in draft["sections"]:
            ids = [i for f in section["findings"] for i in f["claim_ids"]]
            section["findings"] = [{"text": "Everything rose by 777 units.", "claim_ids": ids}]
        return json.dumps(draft)

    done = run_with(tmp_path, library_deps(script={"paper_writer.v1": writer}))
    assert "777" not in done.report and "34 minutes longer" in done.report
    assert "No study with a usable result was found" not in done.report


def test_a_part_the_writer_forgot_is_filled_with_its_results(tmp_path):
    def writer(messages):
        return json.dumps({**json.loads(library.writer(messages)), "sections": []})

    done = run_with(tmp_path, library_deps(script={"paper_writer.v1": writer}))
    assert "34 minutes longer" in done.report


def test_the_same_follow_up_search_is_never_sent_twice(client, run):
    tasks = client.get(f"/api/runs/{run.id}/state").json()["tasks"]
    sent = [t["query_text"] for t in tasks if t["kind"] == "gap"]
    assert len(sent) == len(set(sent))
