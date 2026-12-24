"""Scoring a review against a published one (scripts/compare_review.py), on invented data."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from contracts.models import EvidenceStrength, Strength
from scripts.compare_review import compare, direction
from tests.support.library import library_deps
from tests.support.m0 import runner_for
from tests.unit.test_academic_run import go, settings_for


@pytest.fixture(scope="module")
def done(tmp_path_factory):
    app = create_app(
        settings_for(tmp_path_factory.mktemp("cmp")), runner=runner_for(library_deps())
    )
    with TestClient(app) as c:
        yield app.state.db, go(c)


def test_studies_and_findings_are_counted(done):
    conn, run = done
    paper = next(p for p in run.state["review"]["papers"] if p["read_depth"] == "full_text")
    slot = next(s for s in run.state["review"]["strength"] if s["studies_for"] > 1)
    wrong = "against"
    out = compare(conn, run.id, {
        "studies": [
            {"doi": f"https://doi.org/{paper['doi'].upper()}"},
            {"title": paper["title"].upper()},
            {"title": "A study nobody here has seen"},
        ],
        "findings": [
            {"point": slot["slot_id"], "direction": wrong, "strength": "none"},
        ],
    })  # fmt: skip
    assert [w for _, w in out["studies"]] == ["read in full", "read in full", "not found"]
    assert (out["found"], out["read"], out["agree"], out["too_confident"]) == (2, 2, 0, 1)


def test_a_mistake_in_the_reference_is_said(done):
    conn, run = done
    for bad in (
        {"point": "nope", "direction": "for"},
        {"point": run.state["review"]["strength"][0]["slot_id"], "direction": "up"},
    ):
        with pytest.raises(ValueError):
            compare(conn, run.id, {"findings": [bad]})


def test_direction_needs_a_majority():
    def s(**kw):
        return direction(EvidenceStrength(slot_id="D1S1", strength=Strength.LOW, **kw))

    assert s(studies_for=3, studies_no_effect=1) == "for"
    assert s(studies_for=2, studies_no_effect=2) == "mixed"
    assert s(studies_against=1, studies_mixed=2) == "mixed"
    assert s() is None
