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
from backend.intel import deadlines
from backend.intel.challenge import Vote, outcome_from_judged
from backend.intel.deadlines import find_disputes, published_dates
from backend.pipeline.dates import date_in_text, lost_hedge, published_date
from backend.synth import check
from backend.synth.check import apply_verdicts, statements
from backend.synth.render import _older_note
from backend.synth.report_verify import (
    VerifiedFinding,
    VerifiedReport,
    VerifiedSection,
    verify_report,
)
from contracts.config import Settings, Thresholds
from contracts.llm import (
    ReportDraft,
    ReportFindingDraft,
    ReportSectionDraft,
    VerdictBatch,
    VerdictOut,
)
from contracts.models import (
    Budget,
    CertaintyLabel,
    Claim,
    CoverageState,
    Dimension,
    FailureType,
    Mode,
    Verdict,
)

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
            out = [
                VerdictOut(
                    claim_id=keys[0], passage_id=block, verdict="contradicts", rationale="C1"
                )
            ]
            return SimpleNamespace(value=VerdictBatch(verdicts=out))

    monkeypatch.setattr(check, "fact_lines", lambda conn, claims: {"D1": "x", "ALL": "x"})
    monkeypatch.setattr(check, "weak_claim_ids", lambda conn, claims: set())
    facts = [SimpleNamespace(id="C1")]
    got, unjudged = asyncio.run(check.check_report(Gateway(), None, report(), facts))
    assert asked == [["F1", "F2"], ["B1", "B2", "S1", "S2"], ["F2"], ["B2", "S1", "S2"]]
    assert unjudged == 2 and got.sections == []
    same, unjudged = asyncio.run(check.check_report(Gateway(True), None, report(), facts))
    assert same == report() and unjudged == 6


def test_a_weak_page_cannot_delete_a_finding():
    cites_c1 = statements(report())[0]
    known, weak = {"C1", "C2", "C3"}, {"C1", "C3"}
    assert check.carries("C2 says it ended", cites_c1, weak, known)
    assert check.carries("C1 says the opposite", cites_c1, weak, known)  # misreads its own source
    for rationale in (
        "C3 says it ended",
        "C3 says it ended, unlike C2 and C1",
        "a fact, C2, says it ended",
        "C99 says it ended",
    ):
        assert not check.carries(rationale, cites_c1, weak, known)
    verdicts = {"F1": Verdict.CONTRADICTS, "B1": Verdict.CONTRADICTS}
    got = apply_verdicts(report(), verdicts, frozenset({"F1", "B1"}))
    assert got.sections[0].findings[0].certainty is CertaintyLabel.CONTESTED
    assert got.bottom_line == report().bottom_line and got.dropped == []


def test_look_alike_letters_in_a_month_do_not_crash_the_date_search():
    assert date_in_text("\u017fep 5, 2026 10:30", now=NOW) is None


def test_calls_are_kept_for_writing_and_checking_the_report():
    settings = Settings(env="test", thresholds=Thresholds(trusted_sources=True))
    gateway = ToolGateway(settings=settings, budget=Budget(max_llm_calls=150), mode=Mode.LIVE)
    assert gateway._llm_limit(LLMRole.EXTRACTOR, "extractor.v2") == 138
    assert gateway._llm_limit(LLMRole.VERIFIER, "verifier.v2") == 138
    assert gateway._llm_limit(LLMRole.VERIFIER, "report_check.v2") == 150
    assert gateway._llm_limit(LLMRole.WRITER, "writer.v5") == 150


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


# ------------------------------------------------------------------ CL-37


def claim(cid: str, text: str) -> Claim:
    return Claim(
        id=cid, run_id="R1", slot_id="S1", text=text, quote=text, passage_id="P1",
        status="supported", round=0,
    )  # fmt: skip


def test_different_end_dates_for_one_scheme_are_found_and_the_newest_source_named():
    claims = [
        claim("C1", "Electric two-wheelers registered until July 31, 2026 get PM E-DRIVE money."),
        claim("C2", "The PM E-Drive incentive for two-wheelers continues until 31 March 2028."),
        claim("C3", "PM E-DRIVE for three-wheelers runs until 31 March 2027."),  # another vehicle
        claim("C4", "PM E-DRIVE for two-wheelers was announced on 1 October 2024."),  # not an end
    ]
    (got,) = find_disputes(claims, {"C1": day(2026, 3, 28), "C2": day(2026, 12, 21)})
    assert got.claim_ids == {"C1", "C2"} and got.newest == "C2"
    assert "31 July 2026 [C1] or 31 March 2028 [C2]" in got.sentence()
    assert "The newest source says 31 March 2028 [C2]." in got.sentence()


def test_the_same_end_date_or_an_unnamed_scheme_is_no_dispute():
    same = [claim(i, "FAME runs until 31 March 2024.") for i in ("C1", "C2")]
    unnamed = [claim("C3", "It ends on 1 May 2026."), claim("C4", "It ends on 2 June 2026.")]
    assert find_disputes(same + unnamed, {}) == []


def verified(text: str, **context) -> VerifiedReport:
    draft = ReportDraft(
        decision_summary="",
        sections=[
            ReportSectionDraft(
                dimension_id="D1",
                heading="H",
                findings=[ReportFindingDraft(text=text, claim_ids=["C1"])],
            )
        ],
    )
    dims = [Dimension(id="D1", run_id="R1", name="D")]
    green = {"S1": CoverageState.GREEN}
    return verify_report(
        draft, [claim("C1", "Yulu runs 45,000 bikes.")], dims, green, set(), **context
    )


def test_the_year_of_the_cited_source_may_be_stated_but_no_other_year():
    text = "Yulu ran 45,000 bikes by April 2026."
    assert verified(text).dropped == [text]
    assert verified(text, source_years={"C1": 2026}).dropped == []
    assert verified(text, source_years={"C1": 2025}).dropped == [text]
    assert verified(text, source_years={"C9": 2026}).dropped == [text]


def test_a_finding_on_disputed_claims_is_contested():
    got = verified("Yulu runs 45,000 bikes.", disputed={"C1"})
    assert got.sections[0].findings[0].certainty is CertaintyLabel.CONTESTED


@pytest.mark.parametrize(
    ("verdicts", "want"),
    [
        (["supports", "supports", "contradicts", "contradicts", "contradicts"], "unresolved"),
        (["supports", "contradicts"], "unresolved"),
        (["supports", "supports", "contradicts"], "weakened"),
        (["supports"], "weakened"),
        (["contradicts", "contradicts"], "strengthened"),
    ],
)
def test_pages_that_disagree_do_not_settle_a_challenge(verdicts, want):
    votes = [Vote(f"S{i}", True, Verdict(v)) for i, v in enumerate(verdicts)]
    assert outcome_from_judged(votes).value == want


def outcome(*votes: tuple[str, bool, str]) -> str:
    return outcome_from_judged([Vote(s, ok, Verdict(v)) for s, ok, v in votes]).value


def test_weak_pages_cannot_cancel_a_source_that_backs_the_attack():
    news = ("news", True, "supports")
    blogs = [(f"blog{i}", False, "contradicts") for i in range(5)]
    assert outcome(news, *blogs) == "weakened"
    assert outcome(news, *blogs, ("paper", True, "contradicts")) == "unresolved"
    assert outcome(("blog", False, "supports"), *blogs) == "weakened"


def test_weak_pages_alone_cannot_defeat_an_attack():
    blogs = [(f"blog{i}", False, "contradicts") for i in range(5)]
    assert outcome(*blogs) == "unresolved"
    assert outcome(*blogs, ("paper", True, "contradicts")) == "strengthened"


def test_one_page_counts_once_however_many_passages_it_has():
    page = [("S1", True, "contradicts")] * 4
    assert outcome(*page) == "unresolved"
    assert outcome(("S2", True, "supports"), ("S3", True, "supports"), *page) == "weakened"


def test_a_newest_source_that_cannot_vouch_is_named_as_such():
    claims = [
        claim("C1", "FAME runs until 31 July 2026."),
        claim("C2", "FAME runs until 31 March 2028."),
    ]
    dates = {"C1": day(2026, 3, 28), "C2": day(2026, 12, 21)}
    (got,) = find_disputes(claims, dates, {"C2"})
    assert "31 March 2028 [C2], but it is not an official or news source." in got.sentence()


def test_a_page_dated_after_it_was_read_has_no_date(monkeypatch):
    def dated(when: datetime) -> dict[str, datetime]:
        src = SimpleNamespace(published_at=when, retrieved_at=NOW)
        monkeypatch.setattr(
            deadlines.repo, "get_passage", lambda *_: SimpleNamespace(source_id="S")
        )
        monkeypatch.setattr(deadlines.repo, "get_source", lambda *_: src)
        return published_dates(None, [claim("C1", "x")])

    assert dated(day(2030, 1, 1)) == {}
    assert dated(day(2026, 12, 1)) == {"C1": day(2026, 12, 1)}
    assert dated(datetime(2026, 12, 1)) == {"C1": day(2026, 12, 1)}  # a PDF without a time zone
