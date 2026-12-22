"""Gap task generator (FR-14). Pure and deterministic: no LLM writes these queries.

Every critical slot that is not GREEN gets one follow-up task, using the first query strategy that
has not been tried for that slot. Which strategies are tried is read from the stored task queries:
a strategy counts as tried when its query is (nearly) the same word set as an existing query.
The ladder depends on why the slot is not GREEN.

Focused queries (CL-23) start from the slot's own initial search query instead of its title, keep
only attribute words a search engine can use (no unit ids such as "pct" or "inr") and add the
question's place.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from backend.intel.coverage import CellResult, CoverageSlot
from contracts.models import CoverageState, Scope

SIMILARITY_TRIED = 0.8  # token-set Jaccard at which a query counts as already tried

LADDERS: dict[str, tuple[str, ...]] = {
    "red": ("attributes", "primary_source", "independent_verification", "recent"),
    "conflict": ("conflict_resolution", "primary_source", "independent_verification", "recent"),
    "thin": ("independent_verification", "primary_source", "attributes", "recent"),
}
_STOP = {"a", "an", "and", "are", "for", "in", "of", "on", "or", "the", "to", "with"}
# Attribute-id words that only name a unit or a data type; they make a search worse.
_UNIT_WORDS = {
    "pct", "percent", "inr", "usd", "rs", "eur", "num", "count", "value", "amount", "total",
    "per", "yr", "yoy", "mo", "qty", "id", "flag", "bool",
}  # fmt: skip
HEAD_WORDS = 6  # words kept from the slot's search query, so every strategy adds new words


@dataclass(frozen=True)
class GapTask:
    slot_id: str
    query: str
    strategy: str
    reason: str


def _tokens(text: str) -> frozenset[str]:
    return frozenset(w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP)


def is_tried(query: str, existing: list[str]) -> bool:
    q = _tokens(query)
    for other in existing:
        o = _tokens(other)
        if q and o and len(q & o) / len(q | o) >= SIMILARITY_TRIED:
            return True
    return False


def _place(scope: Scope) -> str:
    return " ".join(x for x in (scope.geography, scope.time_horizon) if x)


def build_query(strategy: str, slot_name: str, attributes: list[str], scope: Scope) -> str:
    attrs = " ".join(a.replace("_", " ") for a in attributes[:3])
    place = _place(scope)
    templates = {
        "attributes": f"{slot_name} {attrs}",
        "primary_source": f"{slot_name} official source regulator notification company filing",
        "independent_verification": f"{slot_name} independent analysis report review",
        "conflict_resolution": f"{slot_name} {attrs} official confirmed figure rate card",
        "recent": f"{slot_name} latest data update",
    }
    return " ".join(f"{templates[strategy]} {place}".split())


FOCUSED_TEMPLATES = {
    "attributes": "{head} {attrs}",
    "primary_source": "{head} official report",
    "independent_verification": "{head} industry analysis",
    "conflict_resolution": "{head} {attrs} official figure",
    "recent": "{head} latest news",
}


def focused_query(
    strategy: str, seed: str, attributes: list[str], place_names: tuple[str, ...]
) -> str:
    """Gap query from the slot's own search query (CL-23). Empty when the strategy adds no word.

    The seed loses stop words and place words and is cut to HEAD_WORDS, the strategy's words are
    added and the place goes last; repeated words are dropped (case-insensitive).
    """
    place_low = {w.lower() for w in place_names}
    head = [
        w
        for w in re.findall(r"[A-Za-z0-9][\w-]*", seed)
        if w.lower() not in _STOP and w.lower() not in place_low
    ][:HEAD_WORDS]
    attr_words = [
        w
        for a in attributes[:3]
        for w in a.replace("_", " ").split()
        if w.lower() not in _UNIT_WORDS and w.lower() not in _STOP
    ]
    if strategy == "attributes" and not attr_words:
        return ""
    text = FOCUSED_TEMPLATES[strategy].format(head=" ".join(head), attrs=" ".join(attr_words))
    words: dict[str, str] = {}
    for w in [*text.split(), *place_names]:
        words.setdefault(w.lower(), w)
    return " ".join(words.values())


def ladder_for(cell: CellResult) -> tuple[str, ...]:
    if cell.state is CoverageState.RED:
        return LADDERS["red"]
    if cell.open_conflicts > 0:
        return LADDERS["conflict"]
    return LADDERS["thin"]


def generate_gap_tasks(
    slots: list[CoverageSlot],
    attributes: dict[str, list[str]],
    cells: list[CellResult],
    existing_queries: dict[str, list[str]],
    scope: Scope,
    *,
    seeds: dict[str, str] | None = None,
    place_names: tuple[str, ...] = (),
    include_red: bool = False,
    include_thin: bool = False,
) -> list[GapTask]:
    """One task per critical, non-GREEN slot; none when every strategy was already tried.

    With `seeds` (slot id -> its initial search query, CL-23) the queries are focused ones; a slot
    without a seed falls back to its name.
    """
    by_slot = {c.slot_id: c for c in cells}
    tasks: list[GapTask] = []
    # Critical gaps first; with `include_red` (CL-27) also the empty non-critical slots.
    for slot in sorted(slots, key=lambda s: not s.critical):
        cell = by_slot.get(slot.id)
        if cell is None or cell.state is CoverageState.GREEN:
            continue
        wanted = include_red if cell.state is CoverageState.RED else include_thin  # CL-34
        if not slot.critical and not wanted:
            continue
        tried = list(existing_queries.get(slot.id, []))
        for strategy in ladder_for(cell):
            attrs = attributes.get(slot.id, [])
            if seeds is None:
                query = build_query(strategy, slot.name, attrs, scope)
            else:
                query = focused_query(strategy, seeds.get(slot.id, slot.name), attrs, place_names)
            if query and not is_tried(query, tried):
                tasks.append(
                    GapTask(
                        slot.id,
                        query,
                        strategy,
                        f"Gap: {slot.name} is {cell.state.value} ({cell.reason.rstrip('.')}); "
                        f"trying the {strategy.replace('_', ' ')} strategy.",
                    )
                )
                break
    return tasks
