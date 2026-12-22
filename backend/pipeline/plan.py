"""Planner (task T03): LLM proposes, deterministic code validates and normalises.

The model never decides ids or budgets. Limits (decision B-12): 4 to 5 dimensions, exactly 2
slots per dimension, exactly 1 task per slot, at most `max_initial_tasks` tasks, at least 3
critical slots.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import replace

from backend.gateway import CallMetrics, GatewayError
from backend.gateway.core import ToolGateway
from backend.gateway.llm import LLMRole
from backend.store import repo
from backend.store.emit import Emitter
from contracts.config import Thresholds
from contracts.events import EventType, PhaseEnteredPayload, PlanCreatedPayload
from contracts.llm import PlanV2
from contracts.models import (
    Budget,
    FailureType,
    Phase,
    Plan,
    PlanDimension,
    PlanSlot,
    PlanTask,
    Scope,
)

DEFAULT_DIMENSIONS = ["demand", "competition", "economics", "regulation", "operations", "risks"]
MIN_DIMENSIONS, MAX_DIMENSIONS = 4, 5
SLOTS_PER_DIMENSION = 2
MIN_CRITICAL_SLOTS = 3


def sanitise_attribute(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def find_violations(plan: Plan, thresholds: Thresholds) -> list[str]:
    """Structural problems that cannot be fixed silently and need a repair attempt."""
    out: list[str] = []
    dims = plan.dimensions
    if not MIN_DIMENSIONS <= len(dims) <= MAX_DIMENSIONS:
        out.append(f"expected {MIN_DIMENSIONS} to {MAX_DIMENSIONS} dimensions, got {len(dims)}")
    names: set[str] = set()
    tasks = critical = 0
    for d in dims:
        if not d.name.strip():
            out.append("a dimension has an empty name")
        if d.name.strip().lower() in names:
            out.append(f"duplicate dimension name: {d.name!r}")
        names.add(d.name.strip().lower())
        if len(d.slots) != SLOTS_PER_DIMENSION:
            out.append(f"dimension {d.name!r} must have exactly 2 slots, got {len(d.slots)}")
        for s in d.slots:
            if not s.name.strip() or not s.description.strip():
                out.append(f"a slot in dimension {d.name!r} has an empty name or description")
            if s.name.strip().lower() in names:
                out.append(f"duplicate name: {s.name!r}")
            names.add(s.name.strip().lower())
            live = [t for t in s.tasks if t.query.strip()]
            if not live:
                out.append(f"slot {s.name!r} has no task with a query")
            tasks += 1 if live else 0
            critical += int(s.critical)
    if tasks > thresholds.max_initial_tasks:
        out.append(f"{tasks} tasks exceed the limit of {thresholds.max_initial_tasks}")
    if critical < MIN_CRITICAL_SLOTS:
        out.append(f"at least {MIN_CRITICAL_SLOTS} critical slots are required, got {critical}")
    return out


def normalise(plan: Plan, budget: Budget) -> Plan:
    """Renumber ids, keep one task per slot, clean attributes, overwrite the budget."""
    task_no = 0
    dims: list[PlanDimension] = []
    for di, d in enumerate(plan.dimensions, start=1):
        slots: list[PlanSlot] = []
        for si, s in enumerate(d.slots, start=1):
            task_no += 1
            query = next((t.query.strip() for t in s.tasks if t.query.strip()), "")
            attrs = list(dict.fromkeys(a for a in map(sanitise_attribute, s.attributes) if a))
            slots.append(
                PlanSlot(
                    id=f"D{di}S{si}",
                    name=s.name.strip(),
                    description=s.description.strip(),
                    critical=s.critical,
                    attributes=attrs,
                    min_independent=max(1, s.min_independent),
                    primary_ok=s.primary_ok,
                    tasks=[PlanTask(id=f"T{task_no}", query=query)],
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
    return Plan(dimensions=dims, budget=budget)


def from_v2(raw: PlanV2, budget: Budget) -> tuple[Plan, dict[str, str]]:
    """The stored plan shape plus each slot's second query, keyed by the normalised slot id."""
    dims = [
        PlanDimension(
            id=d.id,
            name=d.name,
            description=d.description,
            critical=d.critical,
            slots=[
                PlanSlot(
                    id=s.id,
                    name=s.name,
                    description=s.description,
                    critical=s.critical,
                    attributes=s.attributes,
                    min_independent=s.min_independent,
                    primary_ok=s.primary_ok,
                    tasks=[PlanTask(id=s.id, query=q) for q in s.queries[:1]],
                )
                for s in d.slots
            ],
        )
        for d in raw.dimensions
    ]
    plan = Plan(dimensions=dims, budget=budget)
    alts: dict[str, str] = {}
    for di, d in enumerate(raw.dimensions, start=1):
        for si, s in enumerate(d.slots, start=1):
            queries = [q.strip() for q in s.queries if q.strip()]
            if len(queries) > 1 and queries[1].lower() != queries[0].lower():
                alts[f"D{di}S{si}"] = queries[1]
    return plan, alts


def promote_critical(plan: Plan) -> list[str]:
    """Mark slots critical until there are enough; returns the names promoted.

    Critical slots make the stop decision stricter, so this only errs towards saying "not done".
    Slots in critical dimensions go first, in plan order.
    """
    slots = [(not d.critical, s) for d in plan.dimensions for s in d.slots]
    missing = MIN_CRITICAL_SLOTS - sum(s.critical for _, s in slots)
    picked = [s for _, s in sorted(slots, key=lambda x: x[0]) if not s.critical][: max(0, missing)]
    for slot in picked:
        slot.critical = True
    return [s.name for s in picked]


def _merge(a: CallMetrics, b: CallMetrics) -> CallMetrics:
    def add(x: float | None, y: float | None) -> float | None:
        return None if x is None and y is None else (x or 0) + (y or 0)

    return replace(
        b,
        latency_ms=a.latency_ms + b.latency_ms,
        tokens=add(a.tokens, b.tokens),  # type: ignore[arg-type]
        cost_usd=add(a.cost_usd, b.cost_usd),
    )


async def plan_question(
    gateway: ToolGateway,
    question: str,
    scope: Scope,
    budget: Budget,
    thresholds: Thresholds | None = None,
    alt_queries: dict[str, str] | None = None,
    notes: list[str] | None = None,
) -> tuple[Plan, CallMetrics]:
    """Ask the planner, validate in code, allow one repair attempt, else STEP_FAILED.

    With `quality_v2` the planner writes two queries per slot; the second ones are returned through
    `alt_queries` (slot id -> query).
    """
    t = thresholds or Thresholds()
    payload: dict = {
        "question": question,
        "scope": scope.model_dump(),
        "default_dimensions": DEFAULT_DIMENSIONS,
        "rules": {
            "dimensions": f"{MIN_DIMENSIONS} to {MAX_DIMENSIONS}",
            "slots_per_dimension": SLOTS_PER_DIMENSION,
            "queries_per_slot" if t.quality_v2 else "tasks_per_slot": 2 if t.quality_v2 else 1,
            "max_total_tasks": t.max_initial_tasks,
            "min_critical_slots": MIN_CRITICAL_SLOTS,
        },
    }
    prompt, schema = ("planner.v2", PlanV2) if t.quality_v2 else ("planner.v1", Plan)

    async def ask() -> tuple[Plan, dict[str, str], CallMetrics, object]:
        res = await gateway.llm(LLMRole.PLANNER, prompt, schema, payload)
        if isinstance(res.value, PlanV2):
            plan, alts = from_v2(res.value, budget)
        else:
            plan, alts = res.value, {}
        return plan, alts, res.metrics, res.value

    plan, alts, metrics, raw = await ask()
    violations = find_violations(plan, t)
    if violations:
        payload["previous_plan"] = raw.model_dump(mode="json")
        payload["violations"] = violations
        plan, alts, second, raw = await ask()
        remaining = find_violations(plan, t)
        # v2: a plan that is sound apart from its critical flags is not worth failing a run over.
        if t.quality_v2 and remaining and all("critical slots" in v for v in remaining):
            promoted = promote_critical(plan)
            if notes is not None:
                notes.append(
                    "The planner marked too few slots critical; code marked: " + ", ".join(promoted)
                )
            remaining = find_violations(plan, t)
        if remaining:
            raise GatewayError(
                FailureType.STEP_FAILED,
                "planner output still invalid after repair: " + "; ".join(remaining),
            )
        metrics = _merge(metrics, second)
    if alt_queries is not None:
        alt_queries.update(alts)
    return normalise(plan, budget), metrics


async def run_plan(
    gateway: ToolGateway,
    conn: sqlite3.Connection,
    emitter: Emitter,
    run_id: str,
    question: str,
    scope: Scope,
    budget: Budget,
) -> Plan:
    """PLAN phase: announce, plan, persist dimensions/slots/tasks, emit plan.created."""
    emitter.emit(
        EventType.PHASE_ENTERED,
        PhaseEnteredPayload(
            phase=Phase.PLAN,
            reason="Planning: turning the question into dimensions and evidence slots.",
        ),
    )
    alt_queries: dict[str, str] = {}
    notes: list[str] = []
    plan, metrics = await plan_question(
        gateway, question, scope, budget, gateway.settings.thresholds, alt_queries, notes
    )
    for note in notes:
        emitter.emit(EventType.PHASE_ENTERED, PhaseEnteredPayload(phase=Phase.PLAN, reason=note))
    repo.insert_plan(conn, run_id, plan, alt_queries)
    emitter.emit(EventType.PLAN_CREATED, PlanCreatedPayload(plan=plan), metrics=metrics)
    return plan
