"""CL-36: page dates, lost hedges, old facts, and the check of the finished report."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from backend.gateway import GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.llm import LLMRole
from backend.pipeline.dates import date_in_text, lost_hedge, published_date
from backend.synth import check
from backend.synth.check import apply_verdicts, statements
from backend.synth.render import _older_note
from backend.synth.report_verify import VerifiedFinding, VerifiedReport, VerifiedSection
from contracts.config import Settings, Thresholds
from contracts.llm import VerdictBatch, VerdictOut
from contracts.models import Budget, CertaintyLabel, FailureType, Mode, Verdict

NOW = datetime(2026, 12, 22, tzinfo=UTC)


def day(y: int, m: int, d: int) -> datetime:
    return datetime(y, m, d, tzinfo=UTC)


def test_the_pages_own_metadata_beats_a_guess():
    html = '<script>{"datePublished": "2019-08-01T00:00:41+05:30"}</script>'
    assert published_date(html, "", day(2026, 12, 11), now=NOW) == day(2019, 8, 1)
    tag = '<meta content="2024-02-20" property="article:published_time">'
    assert published_date(tag, "", None, now=NOW) == day(2024, 2, 20)


def test_a_guess_from_todays_clock_is_not_a_date_but_an_older_guess_is():
    assert published_date("<p>x</p>", "Prices", day(2026, 12, 21), now=NOW) is None
    assert published_date("<p>x</p>", "Prices", day(2025, 3, 1), now=NOW) == day(2025, 3, 1)


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("This story is from October 30, 2020\n\nDemand rose.", day(2020, 10, 30)),
        ("x" * 5000 + "\nFirst Published: May 29 2024 | 12:42 PM IST", day(2024, 5, 29)),
        ("* Aug 05, 2026 17:36 IST\n", day(2026, 8, 5)),
        ("Policy 2025: Highlights\n\nFeb 20, 2025\n\nRead: 9 mins", day(2025, 2, 20)),
        ("It was formed on 1 January 2015. It is a think tank.", None),
        ("As of June 30, 2025, the fund had spent most of it.", None),
        ("Published 5 January 2031", None),
        ("Published 31 February 2024", None),
    ],
)
def test_only_the_pages_own_date_counts(text, want):
    assert date_in_text(text, now=NOW) == want


@pytest.mark.parametrize(
    ("claim", "quote", "lost"),
    [
        ("Consumers opted for rental.", "consumers would have opted for rental", "would have"),
        ("Prices go below $50.", "prices go below $50 in some cases", "in some cases"),
        ("Scooters cost 65,000.", "These figures assume scooters at 65,000", "assume"),
        ("Yulu will add 3,000 scooters.", "Yulu plans to add 3,000 scooters", None),
        ("A swap costs INR 10.", "a range of up to 75 km, with a single swap costing INR 10", None),
        ("Bounce raised $6.5 million.", "Bounce raised $6.5 million, which will be used", None),
    ],
)
def test_a_hedge_the_source_makes_may_not_disappear(claim, quote, lost):
    assert lost_hedge(claim, quote) == lost


def test_old_and_undated_facts_are_marked():
    older = {"C1": 2020, "C2": 0, "C3": 2019}
    assert _older_note(("C1", "C3", "C9"), older) == " (older sources: 2019 [C3], 2020 [C1])"
    assert _older_note(("C2",), older) == " (undated: [C2])"
    assert _older_note(("C9",), older) == ""


def report() -> VerifiedReport:
    f = [VerifiedFinding(t, ("C1",), CertaintyLabel.SUPPORTED) for t in ("Good.", "Wrong.")]
    return VerifiedReport(
        "Demand is strong. The case is pending.",
        [VerifiedSection("D1", "Law", tuple(f))],
        bottom_line="It is mixed. The case decides it.",
    )


def test_statements_cover_findings_and_every_summary_sentence():
    keys = [(s.key, s.facts) for s in statements(report())]
    assert keys == [
        ("F1", "D1"), ("F2", "D1"), ("B1", "ALL"), ("B2", "ALL"), ("S1", "ALL"), ("S2", "ALL"),
    ]  # fmt: skip


def test_wrong_statements_are_removed_and_listed_and_the_rest_is_untouched():
    got = apply_verdicts(
        report(),
        {
            "F1": Verdict.PARTIAL,
            "F2": Verdict.CONTRADICTS,
            "B1": Verdict.IRRELEVANT,  # a general remark, not a wrong fact
            "B2": Verdict.CONTRADICTS,
            "S2": Verdict.CONTRADICTS,
        },
    )
    assert [f.text for f in got.sections[0].findings] == ["Good."]
    assert got.bottom_line == "It is mixed." and got.decision_summary == "Demand is strong."
    assert got.dropped == ["Wrong.", "The case decides it.", "The case is pending."]


def test_without_verdicts_nothing_is_removed():
    assert apply_verdicts(report(), {}) == report()


def test_a_section_with_no_finding_left_disappears():
    got = apply_verdicts(report(), {"F1": Verdict.CONTRADICTS, "F2": Verdict.CONTRADICTS})
    assert got.sections == []


def test_a_finding_the_judge_cannot_place_is_kept_as_limited_evidence():
    got = apply_verdicts(report(), {"F1": Verdict.IRRELEVANT})
    assert [f.certainty for f in got.sections[0].findings] == [
        CertaintyLabel.SINGLE_ORIGIN,
        CertaintyLabel.SUPPORTED,
    ]


def test_the_judge_is_asked_again_for_what_it_skipped_and_a_failure_changes_nothing(monkeypatch):
    asked: list[list[str]] = []

    class Gateway:
        def __init__(self, fail=False):
            self.fail = fail

        async def llm(self, role, prompt, schema, payload):
            if self.fail:
                raise GatewayError(FailureType.BLOCKED, "down")
            keys = [p["claim_id"] for p in payload["pairs"]]
            asked.append(keys)
            block = payload["pairs"][0]["passage_id"]
            out = [VerdictOut(claim_id=keys[0], passage_id=block, verdict="contradicts")]
            return SimpleNamespace(value=VerdictBatch(verdicts=out))

    monkeypatch.setattr(check, "fact_lines", lambda conn, claims: {"D1": "x", "ALL": "x"})
    got, unjudged = asyncio.run(check.check_report(Gateway(), None, report(), [object()]))
    assert asked == [["F1", "F2"], ["B1", "B2", "S1", "S2"], ["F2"], ["B2", "S1", "S2"]]
    assert unjudged == 2 and got.sections == []
    same, unjudged = asyncio.run(check.check_report(Gateway(True), None, report(), [object()]))
    assert same == report() and unjudged == 6


def test_calls_are_kept_for_writing_and_checking_the_report():
    settings = Settings(env="test", thresholds=Thresholds(trusted_sources=True))
    gateway = ToolGateway(settings=settings, budget=Budget(max_llm_calls=150), mode=Mode.LIVE)
    assert gateway._llm_limit(LLMRole.EXTRACTOR, "extractor.v2") == 138
    assert gateway._llm_limit(LLMRole.VERIFIER, "verifier.v2") == 138
    assert gateway._llm_limit(LLMRole.VERIFIER, "report_check.v1") == 150
    assert gateway._llm_limit(LLMRole.WRITER, "writer.v4") == 150


@pytest.mark.parametrize(
    "page",
    [
        "<meta " * 100_000,
        "<meta " + "datePublished " * 50_000,
        "<meta " + 'content="x" ' * 50_000,
        '"datePublished"' + " " * 500_000,
    ],
    ids=["open tags", "names", "contents", "spaces"],
)
def test_a_hostile_page_cannot_stall_the_date_search(page):
    started = time.perf_counter()
    assert published_date(page, "", None, now=NOW) is None
    assert time.perf_counter() - started < 5  # the first version grew with the square of the size
