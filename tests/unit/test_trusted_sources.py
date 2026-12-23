"""CL-32: reputable sources are recognised, searched for, preferred and required."""

from __future__ import annotations

import asyncio
import json
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.gateway import GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.search import SearchHit
from backend.intel.challenge import Vote, evidence_wanted, outcome_from_judged
from backend.intel.coverage import CoverageClaim, CoverageSlot, compute_cell
from backend.intel.place import place_of
from backend.intel.stop import StopCell, final_decision, next_termination
from backend.pipeline import trust
from backend.pipeline.discover import _Found, _rank_trusted, classify
from backend.synth.report_verify import certainty_for
from backend.synth.writer import fill_open_questions
from contracts.config import Settings, Thresholds
from contracts.llm import ReportDraftV2
from contracts.models import (
    Budget,
    CertaintyLabel,
    Challenge,
    ChallengeOutcome,
    ClaimStatus,
    CoverageState,
    EvidenceSlot,
    FailureType,
    FinalState,
    Mode,
    Passage,
    Scope,
    SourceType,
    TerminationReason,
    Verdict,
)
from tests.support.corpus_run import corpus_deps, extractor
from tests.support.fakes import FakeSearch
from tests.support.m0 import read_events, runner_for, wait_for_status

QUESTION = "Should a startup launch an electric scooter subscription service in Bengaluru in 2027?"


@pytest.mark.parametrize(
    ("url", "stype", "tier"),
    [
        ("https://www.deccanherald.com/a", SourceType.NEWS, 2),
        ("https://www.weforum.org/a", SourceType.NEWS, 2),
        ("https://iisc.ac.in/paper", SourceType.NEWS, 2),
        ("https://evjagruthi.karnataka.gov.in/x", SourceType.REGULATOR, 1),
        ("https://startup-movers.com/x", SourceType.UNKNOWN, 3),
        ("https://datahorizzonresearch.com/x", SourceType.UNKNOWN, 3),
        ("https://www.yulu.bike/pricing", SourceType.COMPANY_PRIMARY, 1),
    ],
)
def test_sites_are_rated_by_who_publishes_them(url, stype, tier):
    got = classify(url, f"{QUESTION} yulu monthly rental price", trusted=True)
    assert got[:2] == (stype, tier)


@pytest.mark.parametrize(
    "host",
    ["marketintelo.com", "thereportcubes.com", "econmarketresearch.com", "markwideresearch.com"],
)
def test_report_shops_are_recognised_by_their_names(host):
    assert trust.is_mill(host)


@pytest.mark.parametrize(
    "host", ["livemint.com", "yulu.bike", "marketplace.org", "researchgate.net"]
)
def test_ordinary_sites_are_not_called_report_shops(host):
    assert not trust.is_mill(host)


def test_a_company_page_vouches_for_the_company_but_not_for_the_market():
    page = ("company_primary", 1, "bouncedaily.in")
    assert trust.carries_weight(*page, "Bounce charges Rs 2,499 a month.")
    assert not trust.carries_weight(*page, "Demand for scooter rentals grew 48% in Bengaluru.")
    assert not trust.carries_weight("unknown", 3, "rentnhop.com", "Rental demand grew 48%.")
    assert trust.carries_weight("news", 2, "thehindu.com", "Rental demand grew 48%.")


def claim(n: int, weight: bool) -> CoverageClaim:
    return CoverageClaim(f"C{n}", "D1S1", f"S{n}", f"O{n}", True, "supports", 3, weight)


def test_many_blogs_are_not_enough_but_one_reputable_source_among_them_is():
    slot = CoverageSlot("D1S1", "D1", "Demand", True, 2, False)
    blogs = [claim(1, False), claim(2, False), claim(3, False)]
    weak = compute_cell(slot, blogs, 0)
    assert weak.state is CoverageState.AMBER and "only blogs" in weak.reason
    assert compute_cell(slot, [*blogs, claim(4, True)], 0).state is CoverageState.GREEN


def found(url: str, snippet: str) -> tuple:
    stype, tier, host = classify(url, QUESTION, trusted=True)
    hit = _Found(SearchHit(url, "", snippet), None, "scooter rental demand bengaluru")
    return (tier, url, url, stype, host, hit)


def test_ranking_prefers_relevant_newspapers_and_limits_unknown_sites():
    good = "scooter rental demand bengaluru"
    rows = [
        found("https://vendor.example/1", good),
        found("https://vendor.example/2", good),
        found("https://vendor.example/3", good),
        found("https://thehindu.com/rental", "scooter rental demand"),
        found("https://reuters.com/other", "cricket results"),
    ]
    hosts = [c[4] for c in _rank_trusted(rows, None, {})]
    assert hosts == ["thehindu.com", "vendor.example", "reuters.com", "vendor.example"]
    assert "vendor.example" not in [c[4] for c in _rank_trusted(rows, None, {"vendor.example": 2})]


def test_trusted_search_covers_official_sites_of_the_place():
    india = trust.trusted_domains(place_of(QUESTION, Scope()))
    assert "*.gov.in" in india and "thehindu.com" in india
    elsewhere = trust.trusted_domains(place_of("Is tea healthy?", Scope()))
    assert "*.gov.in" not in elsewhere and "reuters.com" in elsewhere


def test_search_options_reach_the_provider_and_the_recording_key_only_when_set(tmp_path):
    class Spy(FakeSearch):
        seen: list[dict] = []

        async def search(self, query, *, max_results=8, **options):
            self.seen.append(options)
            return []

    gw = ToolGateway(settings=Settings(env="test"), budget=Budget(), mode=Mode.LIVE, search=Spy())
    asyncio.run(gw.search("plain"))
    asyncio.run(gw.search("sites", include_domains=("a.org",), country="india"))
    assert Spy.seen == [{}, {"include_domains": ["a.org"], "country": "india"}]


@pytest.mark.parametrize(
    ("verdicts", "want"),
    [
        (["contradicts", "contradicts", "irrelevant"], ChallengeOutcome.STRENGTHENED),
        (
            ["contradicts", "contradicts", "supports"],
            ChallengeOutcome.UNRESOLVED,
        ),  # CL-37: pages disagree
        (["partial", "partial", "partial"], ChallengeOutcome.UNRESOLVED),
        (["contradicts", "irrelevant"], ChallengeOutcome.UNRESOLVED),
        ([], ChallengeOutcome.UNRESOLVED),
    ],
)
def test_only_contradicting_evidence_defeats_an_attack(verdicts, want):
    assert (
        outcome_from_judged([Vote(f"S{i}", True, Verdict(v)) for i, v in enumerate(verdicts)])
        is want
    )


def test_unsettled_challenges_are_stated():
    cells = [StopCell("D1S1", "Demand", True, CoverageState.GREEN)]
    ch = Challenge(
        id="H1", run_id="R1", round=1, attack="x", target_slot="D1S1",
        outcome=ChallengeOutcome.UNRESOLVED,
    )  # fmt: skip
    decision = final_decision(cells, 0, [ch], TerminationReason.MAX_ROUNDS)
    assert decision.state is FinalState.SUFFICIENT_WITH_CAVEATS  # nothing was settled
    assert any("1 of 1 challenge(s) could not be settled" in c for c in decision.caveats)


def test_open_questions_are_filled_from_the_weakest_points_when_the_writer_gives_none():
    gaps = [
        {"slot": "Theft", "state": "RED", "critical": False},
        {"slot": "Permits", "state": "AMBER", "critical": True},
    ]
    empty = ReportDraftV2(decision_summary="s")
    assert fill_open_questions(empty, gaps).open_questions[0].startswith("Permits")
    asked = ReportDraftV2(decision_summary="s", open_questions=["Who pays?"])
    assert fill_open_questions(asked, gaps).open_questions == ["Who pays?"]
    assert fill_open_questions(empty, []).open_questions == []


@pytest.mark.parametrize("refused", [False, True])
def test_the_whole_pipeline_runs_with_trusted_sources_on(tmp_path, refused):
    """Second searches go to trusted sites; when the provider refuses the list, the same words are
    searched on the open web and the run still completes."""
    deps = corpus_deps()
    inner = deps.search
    limited: list[str] = []

    class Search:
        name = inner.name

        async def search(self, query, *, max_results=8, include_domains=(), country=None):
            assert country == "india"
            if include_domains:
                limited.append(query)
                if refused:
                    raise GatewayError(FailureType.BLOCKED, "bad domain list")
            return await inner.search(query, max_results=max_results)

    deps.search = Search()
    settings = Settings(
        env="test",
        db_path=tmp_path / "t.db",
        artifact_dir=tmp_path / "art",
        llm_model_fast="f",
        llm_model_strong="s",
        thresholds=Thresholds(trusted_sources=True, sources_per_task=8),
    )
    with TestClient(create_app(settings, runner=runner_for(deps))) as client:
        rid = client.post(
            "/api/runs", json={"question": QUESTION, "budget": {"max_searches": 60}}
        ).json()["id"]
        summary = wait_for_status(client, rid)
        state = client.get(f"/api/runs/{rid}/state").json()
        events = read_events(client, rid)
    assert summary["run"]["status"] == "completed"
    assert limited and state["claims"]
    assert any(e["type"] == "report.verified" for e in events)


def test_a_page_about_another_state_is_not_as_close_as_one_about_the_city():
    place = place_of(QUESTION, Scope())
    assert place.closeness("https://a.gov.in/x", "Karnataka EV policy") == 1.0
    assert place.closeness("https://transport.telangana.gov.in/x", "EV rules") == 0.4
    assert place.closeness("https://a.com/x", "scooters in Paris") == 0.0


def test_the_last_seat_goes_to_a_company_page_when_newspapers_fill_the_rest():
    text = "scooter rental demand bengaluru"
    papers = ["thehindu.com", "livemint.com", "reuters.com", "bbc.com"]
    rows = [found(f"https://{h}/a", text) for h in papers]
    rows.append(found("https://rentals.example/prices", text))
    ranked = [c[4] for c in _rank_trusted(rows, None, {}, 4)]
    assert ranked[3] == "rentals.example" and set(ranked[:3]) < set(papers)


def test_a_finding_that_only_blogs_state_is_limited_evidence_even_in_a_green_slot():
    c = SimpleNamespace(id="C1", slot_id="D1S1", status=ClaimStatus.SUPPORTED)
    green = {"D1S1": CoverageState.GREEN}
    assert certainty_for([c], green, set()) is CertaintyLabel.SUPPORTED
    assert certainty_for([c], green, {"C1"}) is CertaintyLabel.SINGLE_ORIGIN


@pytest.mark.parametrize("max_fetches", [13, 14, 15])
def test_a_follow_up_round_uses_the_pages_it_could_afford(tmp_path, max_fetches):
    """The third live run read 19 of 20 follow-up pages, then discarded them all because the page
    budget ran out (CL-33). What was read must be judged and the challenges settled."""
    deps = corpus_deps(withhold=frozenset({"F08", "F10"}), challenge_pages=frozenset({"F08"}))
    settings = Settings(
        env="test", db_path=tmp_path / "t.db", artifact_dir=tmp_path / "art",
        llm_model_fast="f", llm_model_strong="s",
        thresholds=Thresholds(
            trusted_sources=True, sources_per_task=8, followup_fetch_reserve=0
        ),
    )  # fmt: skip
    with TestClient(create_app(settings, runner=runner_for(deps))) as client:
        budget = {"max_searches": 60, "max_fetches": max_fetches}
        rid = client.post("/api/runs", json={"question": QUESTION, "budget": budget}).json()["id"]
        status = wait_for_status(client, rid)["run"]["status"]
        events = read_events(client, rid)
    assert status == "completed", events[-1]["payload"]
    phases = [e["payload"]["phase"] for e in events
              if e["type"] == "phase.entered" and e["round"] == 1]  # fmt: skip
    assert {"ACQUIRE", "CLAIMS", "VERIFY"} <= set(phases)
    assert any(e["type"] == "challenge.outcome" for e in events)


def test_a_run_that_could_stop_uses_its_rounds_while_points_are_open_and_it_still_gains():
    cells = [
        StopCell("A", "Demand", True, CoverageState.GREEN),
        StopCell("B", "Theft", False, CoverageState.AMBER),
    ]
    ch = Challenge(
        id="H1", run_id="R1", round=1, attack="x", outcome=ChallengeOutcome.STRENGTHENED
    )  # fmt: skip

    def end(cells=cells, round=1, gain=1, thorough=True):
        return next_termination(
            cells, 0, [ch], round=round, max_rounds=2, gain=gain, thorough=thorough
        )

    assert end() is None
    assert end(thorough=False) is TerminationReason.CRITERIA_MET
    assert end(gain=0) is TerminationReason.CRITERIA_MET
    assert end(round=2) is TerminationReason.CRITERIA_MET
    assert end(cells=cells[:1]) is TerminationReason.CRITERIA_MET


def challenges(*outcomes: str) -> list[Challenge]:
    return [
        Challenge(id=f"H{i}", run_id="R1", round=1, attack="x", outcome=ChallengeOutcome(o))
        for i, o in enumerate(outcomes)
    ]


@pytest.mark.parametrize(
    ("outcomes", "solid"),
    [
        (["strengthened", "unresolved"], True),
        (["strengthened", "unresolved", "unresolved", "unresolved", "unresolved"], False),
        (["unresolved"], False),
        (["strengthened", "strengthened", "weakened"], False),
    ],
)
def test_an_answer_is_solid_only_when_most_challenges_were_settled(outcomes, solid):
    cells = [StopCell("A", "Demand", True, CoverageState.GREEN)]
    state = final_decision(cells, 0, challenges(*outcomes), TerminationReason.MAX_ROUNDS).state
    assert (state is FinalState.SUFFICIENT) is solid


def test_the_passages_that_settled_a_challenge_are_read_again_for_that_question():
    slot = EvidenceSlot(
        id="D4S1", run_id="R1", dimension_id="D4", name="Permits", description="Rules"
    )
    settled, open_ = challenges("strengthened", "unresolved")
    settled = settled.model_copy(update={"target_slot": "D4S1", "attack": "Bike taxis are banned."})
    open_ = open_.model_copy(update={"target_slot": "D4S1"})
    ruling = Passage(
        id="P1", source_id="S1", idx=0, char_start=0, char_end=32, text="The court dismissed it."
    )
    ((asked, passages),) = evidence_wanted([settled, open_], {"H0": [ruling]}, [slot])
    assert asked.id == "D4S1" and "Bike taxis are banned." in asked.description
    assert passages == [ruling]


def test_what_settled_a_challenge_becomes_a_cited_claim_and_the_writer_sees_dates(tmp_path):
    """The fourth live run held the ruling that ended a dispute, never extracted it, and reported
    the dispute as pending (CL-35)."""
    asked: list[dict] = []

    def head(messages):
        return json.loads(messages[1]["content"].split("\n\n<source")[0])

    def extract(messages):
        h = head(messages)
        slots = h.get("slots") or [h["slot"]]
        if "is true" not in slots[0]["description"]:
            return extractor(messages)
        asked.append(slots[0])
        body = messages[1]["content"]
        pid, text = re.findall(r'<source id="(P\d+)"[^>]*>\n(.*?)\n</source>', body, re.S)[0]
        quote = " ".join(text.split("\n")[0].split()[:12])
        claim = {"slot_id": slots[0]["id"], "text": "The dispute ended.", "passage_id": pid}
        return json.dumps({"claims": [{**claim, "quote": quote}]})

    def verify(messages):
        rows = [
            {
                "claim_id": p["claim_id"],
                "passage_id": p["passage_id"],
                "verdict": "contradicts" if p["claim_id"].startswith("H") else "supports",
                "rationale": "r",
            }
            for p in head(messages)["pairs"]
        ]
        return json.dumps({"verdicts": rows})

    deps = corpus_deps(
        llm_script={"extractor.v1": extract, "verifier.v1": verify},
        withhold=frozenset({"F08", "F10"}),
        challenge_pages=frozenset({"F08"}),
    )
    settings = Settings(
        env="test", db_path=tmp_path / "t.db", artifact_dir=tmp_path / "art",
        llm_model_fast="f", llm_model_strong="s",
        thresholds=Thresholds(trusted_sources=True, sources_per_task=8),
    )  # fmt: skip
    with TestClient(create_app(settings, runner=runner_for(deps))) as client:
        body = {"question": QUESTION, "budget": {"max_searches": 60}}
        rid = client.post("/api/runs", json=body).json()["id"]
        assert wait_for_status(client, rid)["run"]["status"] == "completed"
        state = client.get(f"/api/runs/{rid}/state").json()
    assert asked
    ended = [c for c in state["claims"] if c["text"] == "The dispute ended."]
    assert ended and all(c["status"] == "supported" for c in ended)
    sent = next(c for c in deps.llm.calls if c["prompt_id"] == "writer.v5")
    rows = json.loads(sent["messages"][1]["content"])["claims"]
    assert any(r["text"] == "The dispute ended." for r in rows)
    assert all("published" in r and "evidence" in r for r in rows)
