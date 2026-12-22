"""Tests never reach the network unless asked to.

A developer's `.env` holds real provider keys, so without this a plain `pytest` run makes paid
calls. Set SARVAM_LIVE_TESTS=1 to run the real-provider tests on purpose.
"""

from __future__ import annotations

import os
import socket

import pytest

LIVE = os.environ.get("SARVAM_LIVE_TESTS") == "1"
# Tests that call a real provider when keys are configured.
REAL_PROVIDER_TESTS = (
    "test_g0_real_search_provider",
    "test_g0_real_llm_provider",
    "test_live_q1_run_reports_latency_calls_tokens_and_cost",
    "test_real_planner_returns_valid_plans_for_all_golden_questions",
)
_LOCAL = {None, "", "localhost", "127.0.0.1", "::1", "testserver", "0.0.0.0"}


def pytest_collection_modifyitems(items):
    if LIVE:
        return
    skip = pytest.mark.skip(reason="real provider test: set SARVAM_LIVE_TESTS=1 (spends credits)")
    for item in items:
        if item.originalname in REAL_PROVIDER_TESTS:
            item.add_marker(skip)


@pytest.fixture(autouse=True, scope="session")
def _no_outbound_network():
    """A backstop for any test the list above misses: name lookups for other hosts fail."""
    if LIVE:
        yield
        return
    real = socket.getaddrinfo

    def guarded(host, *args, **kwargs):
        name = host.decode() if isinstance(host, bytes) else host
        if name in _LOCAL:
            return real(host, *args, **kwargs)
        raise OSError(f"tests may not reach the network (host {name!r}); set SARVAM_LIVE_TESTS=1")

    socket.getaddrinfo = guarded
    try:
        yield
    finally:
        socket.getaddrinfo = real
