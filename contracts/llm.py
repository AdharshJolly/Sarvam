"""Backend-internal LLM input/output schemas.

These validate model output inside the gateway and pipeline. They are NOT part of the REST or event
surface, so they are not exported to TypeScript.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from contracts.models import ConflictKind, Contract, Stance, StudyDesign, Verdict


class ClaimDraft(Contract):
    slot_id: str
    text: str
    entity: str | None = None
    attribute: str | None = None
    value: float | None = None
    unit: str | None = None
    period: str | None = None
    passage_id: str
    quote: str


class ClaimList(Contract):
    claims: list[ClaimDraft] = Field(default_factory=list)


class VerdictOut(Contract):
    claim_id: str
    passage_id: str
    verdict: Verdict
    rationale: str = ""


class VerdictBatch(Contract):
    """Verifier output for a batch of about 5 claim-passage pairs (CL-06)."""

    verdicts: list[VerdictOut] = Field(default_factory=list)


class AttackTarget(Contract):
    slot_id: str | None = None
    claim_id: str | None = None


class AttackDraft(Contract):
    """One challenger attack."""

    attack_hypothesis: str
    target: AttackTarget = Field(default_factory=AttackTarget)
    required_evidence: str = ""
    followup_queries: list[str] = Field(default_factory=list)
    would_change_conclusion_if: str = ""


class ChallengeSet(Contract):
    attacks: list[AttackDraft] = Field(default_factory=list)


class ConflictExplanation(Contract):
    kind: ConflictKind
    explanation: str


class ReportFindingDraft(Contract):
    text: str
    claim_ids: list[str] = Field(default_factory=list)


class ReportSectionDraft(Contract):
    dimension_id: str
    heading: str
    findings: list[ReportFindingDraft] = Field(default_factory=list)


class ReportDraft(Contract):
    decision_summary: str
    sections: list[ReportSectionDraft] = Field(default_factory=list)


# ---------------------------------------------------------------- quality v2 (CL-27)
# Separate classes: the schema is part of the prompt, so changing a v1 class would break replay.


class SlotV2(Contract):
    id: str
    name: str
    description: str
    critical: bool
    attributes: list[str] = Field(default_factory=list)
    min_independent: int = 2
    primary_ok: bool = False
    queries: list[str] = Field(default_factory=list)


class DimensionV2(Contract):
    id: str
    name: str
    description: str = ""
    critical: bool
    slots: list[SlotV2] = Field(default_factory=list)


class PlanV2(Contract):
    dimensions: list[DimensionV2]


class VerdictOutV2(Contract):
    claim_id: str
    passage_id: str
    verdict: Verdict
    relevance: Literal["direct", "background", "off_topic"] = "direct"
    rationale: str = ""


class VerdictBatchV2(Contract):
    verdicts: list[VerdictOutV2] = Field(default_factory=list)


class ReportDraftV2(Contract):
    bottom_line: str = ""
    decision_summary: str
    sections: list[ReportSectionDraft] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- academic research (CL-41)


class AcademicSlot(Contract):
    id: str
    name: str
    description: str
    critical: bool
    proposition: str = ""  # a statement studies can support or contradict; "" when none fits
    attributes: list[str] = Field(default_factory=list)
    queries: list[str] = Field(default_factory=list)


class AcademicDimension(Contract):
    id: str
    name: str
    description: str = ""
    critical: bool
    slots: list[AcademicSlot] = Field(default_factory=list)


class AcademicPlan(Contract):
    review_question: str
    include: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)
    fields: list[str] = Field(default_factory=list)
    year_from: int | None = None
    year_to: int | None = None
    dimensions: list[AcademicDimension]


class ScreenVerdict(Contract):
    paper_id: str
    relevance: int = Field(ge=0, le=3)
    slot_ids: list[str] = Field(default_factory=list)
    design: StudyDesign = StudyDesign.UNKNOWN
    reason: str = ""


class ScreenBatch(Contract):
    papers: list[ScreenVerdict] = Field(default_factory=list)


class CardFieldDraft(Contract):
    value: str
    quote: str
    passage_id: str


class StudyCardDraft(Contract):
    aim: CardFieldDraft | None = None
    sample: CardFieldDraft | None = None
    setting: CardFieldDraft | None = None
    method: CardFieldDraft | None = None
    comparison: CardFieldDraft | None = None
    outcome: CardFieldDraft | None = None
    result: CardFieldDraft | None = None
    uncertainty: CardFieldDraft | None = None
    limitations: CardFieldDraft | None = None
    funding: CardFieldDraft | None = None
    data_source: CardFieldDraft | None = None


class PaperClaimDraft(ClaimDraft):
    own_result: bool = True  # False: the paper is repeating what another paper found
    stance: Stance | None = None


class PaperReading(Contract):
    """Everything read from one paper in one call."""

    design: StudyDesign = StudyDesign.UNKNOWN
    card: StudyCardDraft = Field(default_factory=StudyCardDraft)
    claims: list[PaperClaimDraft] = Field(default_factory=list)


class AskPointDraft(Contract):
    text: str
    passage_id: str
    quote: str
    own_result: bool = True  # false when the passage reports what earlier research found


class AskDraft(Contract):
    """Answerer output (CL-44): an answer to a question about finished research."""

    covered: Literal["yes", "partly", "no"]
    short: str = ""
    points: list[AskPointDraft] = Field(default_factory=list)
    missing: str = ""
    search_words: list[str] = Field(default_factory=list)


class PaperStanceOut(Contract):
    claim_id: str
    stance: Stance | None = None


class PaperStanceBatch(Contract):
    stances: list[PaperStanceOut] = Field(default_factory=list)
