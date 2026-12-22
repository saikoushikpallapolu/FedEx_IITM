"""Shared offline synthetic fixtures for the API failure module tests.

All tests run completely offline without Gemini credentials or network access.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from backend.app.failure_modules.api_failure.contracts_stub import (
    IncidentContext,
    ToolResponse,
)

BASE_TIME = datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc)
DEFAULT_WINDOW = {
    "start": (BASE_TIME - timedelta(minutes=5)).isoformat(),
    "end": (BASE_TIME + timedelta(minutes=15)).isoformat(),
}


class FakeBudget:
    """Simple test implementation of the `BudgetContext` Protocol."""

    def __init__(
        self,
        *,
        max_tool_calls: int = 20,
        max_concurrency: int = 4,
        remaining_secs: float = 60.0,
    ) -> None:
        self.max_tool_calls = max_tool_calls
        self.max_concurrency = max_concurrency
        self.deadline_utc = datetime.now(timezone.utc) + timedelta(seconds=remaining_secs)
        self.used_calls = 0
        self.total_duration_ms = 0.0
        self._remaining_secs = remaining_secs

    def remaining_calls(self) -> int:
        return max(0, self.max_tool_calls - self.used_calls)

    def remaining_seconds(self) -> float:
        return max(0.0, self._remaining_secs)

    def can_call(self, count: int = 1) -> bool:
        return self.remaining_calls() >= count and self.remaining_seconds() > 0

    def consume(self, count: int = 1, duration_ms: float = 0.0) -> None:
        self.used_calls += count
        self.total_duration_ms += duration_ms


class MockConnector:
    """Configurable offline mock matching Relay's read-only API connector contract."""

    def __init__(
        self,
        responses: dict[str, ToolResponse | Exception] | None = None,
        *,
        default_component: str = "ingestion-service",
    ) -> None:
        self._responses = dict(responses or {})
        self.default_component = default_component
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _dispatch(self, name: str, kwargs: dict[str, Any]) -> ToolResponse:
        self.calls.append((name, dict(kwargs)))
        entry = self._responses.get(name)
        if isinstance(entry, Exception):
            raise entry
        if isinstance(entry, ToolResponse):
            return entry
        return ToolResponse(
            source_ref=f"mock:{name}",
            component=kwargs.get("component", self.default_component),
            run=kwargs.get("current_run") or kwargs.get("run"),
            time_window=kwargs.get("time_window", DEFAULT_WINDOW),
            event_time=BASE_TIME + timedelta(minutes=3),
            captured_at=BASE_TIME + timedelta(minutes=4),
            freshness="unknown",
            availability="missing",
            coverage="none",
            data={},
            provenance={"source": "mock_default_missing"},
        )

    def get_metrics(self, **kwargs: Any) -> ToolResponse:
        return self._dispatch("get_metrics", kwargs)

    def get_recent_errors(self, **kwargs: Any) -> ToolResponse:
        return self._dispatch("get_recent_errors", kwargs)

    def get_recent_changes(self, **kwargs: Any) -> ToolResponse:
        return self._dispatch("get_recent_changes", kwargs)

    def get_dependencies(self, **kwargs: Any) -> ToolResponse:
        return self._dispatch("get_dependencies", kwargs)

    def compare_runs(self, **kwargs: Any) -> ToolResponse:
        return self._dispatch("compare_runs", kwargs)

    def get_api_metrics(self, **kwargs: Any) -> ToolResponse:
        return self._dispatch("get_api_metrics", kwargs)

    def get_api_responses(self, **kwargs: Any) -> ToolResponse:
        return self._dispatch("get_api_responses", kwargs)

    def get_retry_history(self, **kwargs: Any) -> ToolResponse:
        return self._dispatch("get_retry_history", kwargs)

    def get_quota_history(self, **kwargs: Any) -> ToolResponse:
        return self._dispatch("get_quota_history", kwargs)

    def get_peer_consumer_health(self, **kwargs: Any) -> ToolResponse:
        return self._dispatch("get_peer_consumer_health", kwargs)

    def get_provider_health(self, **kwargs: Any) -> ToolResponse:
        return self._dispatch("get_provider_health", kwargs)


def make_response(
    tool_name: str,
    data: dict[str, Any],
    *,
    component: str = "ingestion-service",
    event_offset_min: int = 3,
    freshness: str = "fresh",
    availability: str = "available",
    coverage: str = "complete",
    clock_uncertainty_ms: int = 0,
    source_event_id: str | None = None,
    retries: int = 0,
    error: str | None = None,
) -> ToolResponse:
    """Helper to build a clean synthetic `ToolResponse`."""
    prov: dict[str, Any] = {
        "source": "synthetic_fixture",
        "clock_uncertainty_ms": clock_uncertainty_ms,
    }
    if source_event_id:
        prov["source_event_id"] = source_event_id
    return ToolResponse(
        source_ref=f"synthetic:{tool_name}",
        component=component,
        time_window=DEFAULT_WINDOW,
        event_time=BASE_TIME + timedelta(minutes=event_offset_min),
        captured_at=BASE_TIME + timedelta(minutes=event_offset_min + 1),
        freshness=freshness,
        availability=availability,
        coverage=coverage,
        data=data,
        provenance=prov,
        retries=retries,
        error=error,
    )


def make_incident(
    *,
    incident_id: str = "INC-SYN-001",
    component: str = "ingestion-service",
    target_service: str = "upstream-api",
    peer_consumers: list[str] | None = None,
    symptoms: list[dict[str, Any]] | None = None,
) -> IncidentContext:
    """Helper to build a generic synthetic `IncidentContext` (no hardcoded IDs in prod code)."""
    return IncidentContext(
        incident_id=incident_id,
        alert_ids=[f"ALT-{incident_id}"],
        component=component,
        target_service=target_service,
        run="run-current",
        baseline_run="run-baseline",
        peer_consumers=peer_consumers if peer_consumers is not None else ["peer-consumer-a"],
        time_window=DEFAULT_WINDOW,
        symptoms=symptoms or [],
    )


@pytest.fixture
def base_dependencies() -> ToolResponse:
    return make_response(
        "get_dependencies",
        {
            "graph_snapshot_id": "graph-snap-001",
            "nodes": ["upstream-api", "ingestion-service", "reporting-db", "dashboard"],
            "edges": [
                {
                    "source": "upstream-api",
                    "target": "ingestion-service",
                    "status": "confirmed",
                    "source_id": "registry",
                },
                {
                    "source": "ingestion-service",
                    "target": "reporting-db",
                    "status": "confirmed",
                    "source_id": "lineage",
                },
            ],
        },
        event_offset_min=0,
    )
