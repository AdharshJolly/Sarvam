"""Planning a literature review (CL-41): the review question, what counts as a relevant study, and
the points the studies have to settle. The model proposes; code validates, renumbers and stores.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from backend.gateway import GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.llm import LLMRole
from backend.pipeline.plan import promote_critical, sanitise_attribute
from backend.store import papers
from backend.store.emit import Emitter
from backend.store.repo import insert_plan
from contracts.events import (
    EventType,
    PhaseEnteredPayload,
    PlanCreatedPayload,
    ReviewUpdatedPayload,
)
from contracts.llm import AcademicPlan
from contracts.models import (
    Budget,
    FailureType,
    Phase,
    Plan,
    PlanDimension,
    PlanSlot,
    PlanTask,
    Review,
    ReviewProtocol,
    Run,
)

FIELDS = (
    "medicine", "biology", "psychology", "computer_science", "statistics", "mathematics",
    "physics", "engineering", "economics", "social_science", "education", "environment",
    "humanities", "other",
)  # fmt: skip
MIN_DIMENSIONS, MAX_DIMENSIONS = 2, 5
MAX_SLOTS_PER_DIMENSION = 3
MIN_SLOTS, MAX_SLOTS = 3, 10
# A review reads whole papers, so it gets more time than a web run. Money and calls stay capped.
WALL_SOFT_SECONDS, WALL_HARD_SECONDS = 1500, 1800


def academic_budget(base: Budget) -> Budget:
    return base.model_copy(
        update={
            "max_wall_seconds_soft": max(base.max_wall_seconds_soft, WALL_SOFT_SECONDS),
            "max_wall_seconds_hard": max(base.max_wall_seconds_hard, WALL_HARD_SECONDS),
        }
    )


def violations(plan: AcademicPlan) -> list[str]:
    out: list[str] = []
    dims = plan.dimensions
    if not plan.review_question.strip():
        out.append("review_question is empty")
    if not MIN_DIMENSIONS <= len(dims) <= MAX_DIMENSIONS:
        out.append(f"expected {MIN_DIMENSIONS} to {MAX_DIMENSIONS} dimensions, got {len(dims)}")
    names: set[str] = set()
    total = 0
    for d in dims:
        if not d.name.strip() or d.name.strip().lower() in names:
            out.append(f"dimension name is empty or repeated: {d.name!r}")
        names.add(d.name.strip().lower())
        if not 1 <= len(d.slots) <= MAX_SLOTS_PER_DIMENSION:
            out.append(f"dimension {d.name!r} needs 1 to {MAX_SLOTS_PER_DIMENSION} slots")
        for s in d.slots:
            total += 1
            if not s.name.strip() or not s.description.strip():
                out.append(f"a slot in {d.name!r} has an empty name or description")
            if s.name.strip().lower() in names:
                out.append(f"repeated name: {s.name!r}")
            names.add(s.name.strip().lower())
            if not any(q.strip() for q in s.queries):
                out.append(f"slot {s.name!r} has no search query")
    if dims and not MIN_SLOTS <= total <= MAX_SLOTS:
        out.append(f"expected {MIN_SLOTS} to {MAX_SLOTS} slots in total, got {total}")
    return out


def _years(plan: AcademicPlan, this_year: int) -> tuple[int | None, int | None]:
    """The publication years to search, or None where the planner's limit makes no sense."""
    lo = plan.year_from if plan.year_from and 1800 <= plan.year_from <= this_year else None
    hi = plan.year_to if plan.year_to and 1800 <= plan.year_to < this_year else None
    return (None, None) if lo and hi and lo > hi else (lo, hi)


def normalise(
    raw: AcademicPlan, budget: Budget, this_year: int
) -> tuple[Plan, ReviewProtocol, dict[str, str]]:
    """The stored plan, the protocol, and each slot's question in plain words (for the search by
    meaning), keyed by slot id."""
    dims: list[PlanDimension] = []
    propositions: dict[str, str] = {}
    meaning: dict[str, str] = {}
    number = 0
    for di, d in enumerate(raw.dimensions, 1):
        slots = []
        for si, s in enumerate(d.slots, 1):
            number += 1
            sid = f"D{di}S{si}"
            queries = [q.strip() for q in s.queries if q.strip()]
            if s.proposition.strip():
                propositions[sid] = s.proposition.strip()
            meaning[sid] = queries[1] if len(queries) > 1 else s.description.strip()
            slots.append(
                PlanSlot(
                    id=sid,
                    name=s.name.strip(),
                    description=s.description.strip(),
                    critical=s.critical,
                    attributes=list(
                        dict.fromkeys(a for a in map(sanitise_attribute, s.attributes) if a)
                    ),
                    min_independent=2,
                    primary_ok=False,
                    tasks=[PlanTask(id=f"T{number}", query=queries[0].replace('"', " ").strip())],
                )
            )
        dims.append(
            PlanDimension(
                id=f"D{di}",
                name=d.name.strip(),
                description=d.description.strip(),
                critical=d.critical or any(s.critical for s in slots),
                slots=slots,
            )
        )
    lo, hi = _years(raw, this_year)
    protocol = ReviewProtocol(
        review_question=raw.review_question.strip(),
        include=[x.strip() for x in raw.include if x.strip()][:6],
        exclude=[x.strip() for x in raw.exclude if x.strip()][:6],
        fields=[f for f in dict.fromkeys(raw.fields) if f in FIELDS],
        year_from=lo,
        year_to=hi,
        propositions=propositions,
    )
    return Plan(dimensions=dims, budget=budget), protocol, meaning


async def run_plan(gateway: ToolGateway, conn: sqlite3.Connection, em: Emitter, run: Run) -> Plan:
    em.emit(
        EventType.PHASE_ENTERED,
        PhaseEnteredPayload(
            phase=Phase.PLAN,
            reason="Planning the review: what counts as a relevant study, and what the studies "
            "have to show.",
        ),
    )
    payload: dict = {
        "question": run.question,
        "scope": run.scope.model_dump(),
        "fields_allowed": list(FIELDS),
        "rules": {
            "dimensions": f"{MIN_DIMENSIONS} to {MAX_DIMENSIONS}",
            "slots_per_dimension": f"1 to {MAX_SLOTS_PER_DIMENSION}",
            "slots_in_total": f"{MIN_SLOTS} to {MAX_SLOTS}",
        },
    }
    res = await gateway.llm(LLMRole.PLANNER, "paper_planner.v1", AcademicPlan, payload)
    problems = violations(res.value)
    if problems:
        payload["previous_plan"] = res.value.model_dump(mode="json")
        payload["violations"] = problems
        res = await gateway.llm(LLMRole.PLANNER, "paper_planner.v1", AcademicPlan, payload)
        if problems := violations(res.value):
            raise GatewayError(
                FailureType.STEP_FAILED,
                "planner output still invalid after repair: " + "; ".join(problems),
            )
    plan, protocol, meaning = normalise(res.value, run.budget, datetime.now(UTC).year)
    promote_critical(plan)
    insert_plan(conn, run.id, plan, meaning)
    papers.set_protocol(conn, run.id, protocol)
    em.emit(EventType.PLAN_CREATED, PlanCreatedPayload(plan=plan), metrics=res.metrics)
    em.emit(
        EventType.REVIEW_UPDATED,
        ReviewUpdatedPayload(
            review=Review(protocol=protocol), note=f"Review question: {protocol.review_question}"
        ),
    )
    return plan
