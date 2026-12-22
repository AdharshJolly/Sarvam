"""Quality pipeline v2 (CL-27): the deterministic rules around the v2 prompts."""

from __future__ import annotations

from backend.gateway.core import ToolGateway
from backend.gateway.llm import LLMRole
from backend.gateway.search import SearchHit
from backend.intel.conflicts import ConflictClaim, detect_conflicts
from backend.intel.stop import StopCell, final_decision
from backend.intel.verify import apply_relevance
from backend.pipeline.discover import classify, queries_for, relevance
from backend.pipeline.plan import find_violations, from_v2, normalise, promote_critical
from backend.synth.report_verify import VerifiedFinding, merge_findings
from backend.synth.writer import merge_duplicates
from contracts.config import Settings, Thresholds
from contracts.llm import PlanV2, VerdictOutV2
from contracts.models import (
    Budget,
    CertaintyLabel,
    CoverageState,
    Mode,
    Scope,
    SourceType,
    Task,
    TerminationReason,
    Verdict,
)


def verdict(v: str, rel: str) -> VerdictOutV2:
    return VerdictOutV2(claim_id="C1", passage_id="P1", verdict=v, relevance=rel, rationale="why")


def test_an_off_topic_claim_is_no_evidence_however_well_quoted():
    assert apply_relevance(verdict("supports", "off_topic"))[0] is Verdict.IRRELEVANT


def test_background_evidence_can_never_count_as_full_support():
    assert apply_relevance(verdict("supports", "background"))[0] is Verdict.PARTIAL
    assert apply_relevance(verdict("partial", "background"))[0] is Verdict.PARTIAL


def test_a_contradiction_stays_a_contradiction_whatever_its_relevance():
    assert apply_relevance(verdict("contradicts", "off_topic"))[0] is Verdict.CONTRADICTS


def test_direct_support_is_unchanged():
    assert apply_relevance(verdict("supports", "direct")) == (Verdict.SUPPORTS, "why")


def test_v2_round_zero_searches_the_two_planned_queries():
    task = Task(id="T1", run_id="R", slot_id="D1S1", query_text="a b", alt_query="c d")
    assert queries_for(task, None, Scope(), 2, v2=True) == ["a b", "c d"]


def test_v2_never_reorders_the_first_query_when_there_is_no_second():
    task = Task(id="T1", run_id="R", slot_id="D1S1", query_text="fleet size in Pune")
    second = queries_for(task, None, Scope(), 2, v2=True)[1]
    assert second.startswith("fleet size in Pune") and second != task.query_text


def test_v2_follow_up_tasks_spend_one_search_each():
    task = Task(id="T9", run_id="R", slot_id="D1S1", query_text="a b", round=1)
    assert queries_for(task, None, Scope(), 2, v2=True) == ["a b"]


def test_an_about_page_is_a_company_source_only_for_a_company_in_the_research():
    context = "Should we compete with Yulu in Bengaluru? yulu bounce monthly plan"
    assert classify("https://www.yulu.bike/pricing", context)[:2] == (SourceType.COMPANY_PRIMARY, 1)
    assert classify("https://atommobility.com/about", context)[:2] == (SourceType.UNKNOWN, 3)
    # v1 (no context) keeps the old rule, so older recordings replay unchanged
    assert classify("https://atommobility.com/about")[0] is SourceType.COMPANY_PRIMARY


def test_generic_words_never_make_a_domain_a_named_company():
    context = "electric scooter rental market"
    assert classify("https://electric.example/about", context)[0] is SourceType.UNKNOWN


def test_institutes_read_as_reports_and_video_pages_as_blogs():
    assert classify("https://theicct.org/x", "q")[:2] == (SourceType.NEWS, 2)
    assert classify("https://www.youtube.com/watch?v=1", "q")[:2] == (SourceType.BLOG, 3)


def test_relevance_is_the_share_of_query_words_in_the_hit():
    hit = SearchHit(url="https://x.example/yulu", title="Yulu monthly plan", snippet="")
    assert relevance(hit, "yulu monthly plan price") == 0.75
    assert relevance(hit, "") == 0.0


def _plan_v2() -> PlanV2:
    slot = {"description": "d", "critical": True, "queries": ["first q", "second q"]}
    return PlanV2.model_validate(
        {
            "dimensions": [
                {
                    "id": "x",
                    "name": "Demand",
                    "critical": True,
                    "slots": [
                        {"id": "a", "name": "One", **slot},
                        {"id": "b", "name": "Two", **slot, "queries": ["same", "Same"]},
                    ],
                }
            ]
        }
    )


def test_a_v2_plan_keeps_the_first_query_as_the_task_and_the_second_beside_it():
    plan, alts = from_v2(_plan_v2(), Budget())
    stored = normalise(plan, Budget())
    assert [s.tasks[0].query for s in stored.dimensions[0].slots] == ["first q", "same"]
    assert alts == {"D1S1": "second q"}  # a repeated query is not a second search


def test_duplicate_facts_reach_the_writer_once_with_every_claim_id():
    rows = [
        {"id": "C1", "dimension_id": "D1", "text": "Bounce has 1,500 scooters.", "source_tier": 3},
        {"id": "C2", "dimension_id": "D1", "text": "bounce has 1500 scooters", "source_tier": 2},
        {"id": "C3", "dimension_id": "D1", "text": "Bounce has 1,500 scooters", "source_tier": 2},
    ]
    merged = merge_duplicates(rows)
    assert [m["id"] for m in merged] == ["C1", "C2"]  # "1500" and "1,500" differ as words
    assert merged[0]["same_as"] == ["C3"] and merged[0]["source_tier"] == 2


def test_identical_findings_become_one_citing_both():
    a = VerifiedFinding("Vogo has 350 scooters.", ("C13",), CertaintyLabel.SUPPORTED)
    b = VerifiedFinding("Vogo has 350 scooters", ("C18",), CertaintyLabel.SUPPORTED)
    assert [f.claim_ids for f in merge_findings([a, b])] == [("C13", "C18")]


def test_an_empty_non_critical_slot_is_named_in_the_caveats():
    cells = [StopCell("D1S1", "Payback", False, CoverageState.RED)]
    decision = final_decision(cells, 0, [], TerminationReason.BUDGET)
    assert "No evidence yet for: Payback." in decision.caveats


def test_too_few_critical_slots_are_promoted_not_fatal():
    dims = [
        {
            "id": f"D{i}",
            "name": f"dim {i}",
            "critical": i == 3,
            "slots": [
                {
                    "id": f"D{i}S{j}",
                    "name": f"slot {i}{j}",
                    "description": "d",
                    "critical": False,
                    "queries": [f"q{i}{j} one", f"q{i}{j} two"],
                }
                for j in (1, 2)
            ],
        }
        for i in range(1, 5)
    ]
    plan, _ = from_v2(PlanV2.model_validate({"dimensions": dims}), Budget())
    assert find_violations(plan, Thresholds())
    assert promote_critical(plan) == ["slot 31", "slot 32", "slot 11"]
    assert find_violations(plan, Thresholds()) == []


def test_a_finished_run_stops_counting_time():
    now = [100.0]
    gateway = ToolGateway(
        settings=Settings(), budget=Budget(), mode=Mode.LIVE, clock=lambda: now[0]
    )
    now[0] = 112.0
    gateway.finish()
    now[0] = 500.0
    assert gateway.elapsed() == 12.0


def _value(claim_id: str, quote: str, value: float) -> ConflictClaim:
    return ConflictClaim(
        claim_id,
        "D1S1",
        "swap",
        "cost",
        value,
        "INR",
        None,
        quote,
        "t",
        "P1",
        "S1",
        "news",
        2,
        "example.org",
        None,
        "supports",
    )


def test_the_two_ends_of_a_range_are_not_a_disagreement():
    ends = [_value("C1", "about Rs 1.2 to 1.5 per km", 1.2), _value("C2", "Rs 1.2 to 1.5", 1.5)]
    assert detect_conflicts(ends, skip_ranges=True) == []
    assert len(detect_conflicts(ends)) == 1
    apart = [_value("C1", "it costs Rs 1.2 per km", 1.2), _value("C2", "we pay Rs 1.5", 1.5)]
    assert len(detect_conflicts(apart, skip_ranges=True)) == 1


def test_the_writer_keeps_calls_the_research_stages_cannot_spend():
    gateway = ToolGateway(settings=Settings(), budget=Budget(max_llm_calls=150), mode=Mode.LIVE)
    assert gateway._llm_limit(LLMRole.EXTRACTOR) == 147
    assert gateway._llm_limit(LLMRole.WRITER) == 150


def test_the_quality_pipeline_batches_extraction_unless_told_otherwise():
    assert Settings.from_env({}).extractor_batch_size == 3
    assert Settings.from_env({"SARVAM_QUALITY_V2": "0"}).extractor_batch_size == 1
    assert Settings.from_env({"SARVAM_EXTRACTOR_BATCH_SIZE": "2"}).extractor_batch_size == 2


def test_a_green_slot_with_only_weak_sources_is_said_so():
    cells = [
        StopCell("D1S1", "Theft rates", True, CoverageState.GREEN, weak_sources=True),
        StopCell("D1S2", "Permits", True, CoverageState.GREEN),
    ]
    decision = final_decision(cells, 0, [], TerminationReason.BUDGET)
    note = next(c for c in decision.caveats if c.startswith("Rests only on"))
    assert "Theft rates" in note and "Permits" not in note
