from __future__ import annotations

from datetime import datetime, timezone

import pytest

from backend.app.failure_modules.api_failure.contracts_stub import Evidence
from backend.app.investigation.proof_engine.schemas import Hypothesis


@pytest.fixture
def evidence() -> Evidence:
    return Evidence(
        id="E1",
        source_ref="synthetic:test",
        component="api",
        event_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
        captured_at=datetime(2026, 1, 1, 0, 1, tzinfo=timezone.utc),
        time_window={"start": "2026-01-01T00:00:00Z", "end": "2026-01-01T00:05:00Z"},
        freshness="fresh",
        availability="available",
        coverage="complete",
        redacted_value={"status_code": 429, "quota_reduced": True},
        provenance={"tool_name": "mock", "source_type": "external"},
    )


@pytest.fixture
def hypotheses() -> list[Hypothesis]:
    return [
        Hypothesis(id="H1", title="Provider API quota reduction", mechanism="quota reduction caused HTTP 429", category="rate_limit_quota", component="api"),
        Hypothesis(id="H2", title="Local database failure", mechanism="database failure", category="database", component="database"),
    ]
