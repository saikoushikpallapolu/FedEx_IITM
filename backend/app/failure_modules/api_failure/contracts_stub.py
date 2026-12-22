"""TEMPORARY shared Relay contract stubs for the API failure module.

STATUS: TEMPORARY
These Pydantic models and Python Protocols mirror the contracts specified in
Relay's Level 1 Design Brief (v2.0) and Round 1 Architecture & Workflow Appendix.
They exist only because the team's shared packages (`backend/app/models/`,
`backend/app/connectors/`, `backend/app/core/`, `backend/app/investigation/`)
have not yet been created in this repository.

INTEGRATION REQUIREMENTS:
When the shared Relay packages are available, replace imports from this module
with the canonical shared contracts:
- `Evidence`, `PredictionState`, `ConfidenceStatus` -> `backend/app/models/`
- `ToolResult`, `ApiConnectorProtocol`, `DependencyGraphView` -> `backend/app/connectors/`
- `BudgetContext` -> `backend/app/core/`
- `LLMClient` -> `backend/app/core/` (shared Gemini client interface)
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, field_validator


def ensure_utc(dt: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC.

    Naive datetimes are assumed UTC and explicitly marked; callers should pass
    timezone-aware values so original offsets can be preserved in provenance.
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class PredictionState(str, Enum):
    """TEMPORARY: Relay's exact four prediction evaluation states."""

    SUPPORTS = "SUPPORTS"
    CONTRADICTS = "CONTRADICTS"
    NEUTRAL = "NEUTRAL"
    UNKNOWN = "UNKNOWN"


class ConfidenceStatus(str, Enum):
    """TEMPORARY: Relay's shared confidence levels (assigned centrally, NOT here)."""

    SUPPORTED_HIGH = "supported/high"
    SUPPORTED_MODERATE = "supported/moderate"
    SUSPECTED_LOW = "suspected/low"
    INCONCLUSIVE = "inconclusive"


class Evidence(BaseModel):
    """TEMPORARY: Shared Relay evidence record contract."""

    model_config = ConfigDict(extra="allow")

    id: str = Field(..., description="Unique identifier for this evidence record.")
    source_ref: str = Field(..., description="Source system or tool reference.")
    component: str = Field(..., description="Component ID covered by this evidence.")
    run: str | None = Field(default=None, description="Run or deployment identifier, if scoped.")
    time_window: dict[str, Any] = Field(
        default_factory=dict,
        description="Start/end UTC window covered by this evidence.",
    )
    event_time: datetime = Field(..., description="Normalized UTC event timestamp.")
    captured_at: datetime = Field(..., description="Normalized UTC capture timestamp.")
    freshness: str = Field(
        ...,
        description="Freshness state, e.g. 'fresh', 'stale', 'unknown'.",
    )
    availability: str = Field(
        ...,
        description="Availability state, e.g. 'available', 'denied', 'missing', 'unsupported', 'error', 'timeout', 'partial'.",
    )
    coverage: str = Field(
        ...,
        description="Coverage state, e.g. 'complete', 'partial', 'none', 'unknown'.",
    )
    redacted_value: dict[str, Any] = Field(
        default_factory=dict,
        description="Redacted observation payload safe for storage and LLM prompts.",
    )
    provenance: dict[str, Any] = Field(
        default_factory=dict,
        description="Origin metadata (tool name, original timestamps, clock uncertainty, scope, etc.).",
    )

    @field_validator("event_time", "captured_at", mode="after")
    @classmethod
    def _normalize_to_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


class ToolResponse(BaseModel):
    """TEMPORARY: Standard envelope returned by read-only Relay connectors."""

    model_config = ConfigDict(extra="allow")

    source_ref: str
    component: str
    run: str | None = None
    time_window: dict[str, Any] = Field(default_factory=dict)
    event_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    captured_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    freshness: str = "fresh"
    availability: str = "available"
    coverage: str = "complete"
    data: dict[str, Any] = Field(default_factory=dict)
    provenance: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    retries: int = 0
    duration_ms: float = 0.0

    @field_validator("event_time", "captured_at", mode="after")
    @classmethod
    def _normalize_to_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


class IncidentContext(BaseModel):
    """TEMPORARY: Input context passed by Relay's central workflow node."""

    model_config = ConfigDict(extra="allow")

    incident_id: str
    alert_ids: list[str] = Field(default_factory=list)
    component: str
    target_service: str | None = None
    run: str | None = None
    baseline_run: str | None = None
    peer_consumers: list[str] = Field(default_factory=list)
    time_window: dict[str, Any] = Field(default_factory=dict)
    symptoms: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Observed alert symptoms; each item may include id, type, component, description, observed_at.",
    )
    hints: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional non-authoritative triage hints (never used to hardcode diagnoses).",
    )


class DependencyEdge(BaseModel):
    """TEMPORARY: Edge returned inside the shared dependency graph snapshot."""

    model_config = ConfigDict(extra="allow")

    source: str
    target: str
    direction: str = "upstream_to_downstream"
    status: str = Field(default="confirmed", description="'confirmed' or 'assumed'.")
    source_id: str | None = None
    last_verified_at: datetime | None = None
    confidence: str | None = None


class DependencyGraphSnapshot(BaseModel):
    """TEMPORARY: Read-only snapshot produced by shared `get_dependencies()`."""

    model_config = ConfigDict(extra="allow")

    nodes: list[str] = Field(default_factory=list)
    edges: list[DependencyEdge] = Field(default_factory=list)
    graph_snapshot_id: str | None = None

    def has_confirmed_path(self, source: str, target: str) -> bool:
        """Check whether a directed path of confirmed edges connects source -> target."""
        if source == target:
            return True
        adj: dict[str, list[str]] = {}
        for edge in self.edges:
            if edge.status == "confirmed":
                adj.setdefault(edge.source, []).append(edge.target)
        visited: set[str] = set()
        stack = [source]
        while stack:
            node = stack.pop()
            if node == target:
                return True
            if node in visited:
                continue
            visited.add(node)
            stack.extend(adj.get(node, ()))
        return False

    def has_any_path(self, source: str, target: str) -> bool:
        """Check whether any directed path (confirmed or assumed) connects source -> target."""
        if source == target:
            return True
        adj: dict[str, list[str]] = {}
        for edge in self.edges:
            adj.setdefault(edge.source, []).append(edge.target)
        visited: set[str] = set()
        stack = [source]
        while stack:
            node = stack.pop()
            if node == target:
                return True
            if node in visited:
                continue
            visited.add(node)
            stack.extend(adj.get(node, ()))
        return False


@runtime_checkable
class BudgetContext(Protocol):
    """TEMPORARY: Protocol for the shared investigation budget manager."""

    max_tool_calls: int
    max_concurrency: int
    deadline_utc: datetime | None

    def remaining_calls(self) -> int:
        ...

    def remaining_seconds(self) -> float:
        ...

    def can_call(self, count: int = 1) -> bool:
        ...

    def consume(self, count: int = 1, duration_ms: float = 0.0) -> None:
        ...


@runtime_checkable
class LLMClient(Protocol):
    """TEMPORARY: Injectable structured LLM interface shared with Relay core."""

    def generate_structured(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        ...


@runtime_checkable
class ApiConnectorProtocol(Protocol):
    """TEMPORARY: Read-only tool connector contract for Relay's shared registry.

    Any connector implementation may expose a subset of these methods; missing
    or unsupported methods are surfaced explicitly as UNKNOWN evidence.
    """

    def get_metrics(self, component: str, time_window: dict[str, Any], **kwargs: Any) -> ToolResponse:
        ...

    def get_recent_errors(self, component: str, time_window: dict[str, Any], **kwargs: Any) -> ToolResponse:
        ...

    def get_recent_changes(self, component: str, time_window: dict[str, Any], **kwargs: Any) -> ToolResponse:
        ...

    def get_dependencies(self, component: str, time_window: dict[str, Any], **kwargs: Any) -> ToolResponse:
        ...

    def compare_runs(
        self,
        component: str,
        current_run: str | None,
        baseline_run: str | None,
        time_window: dict[str, Any],
        **kwargs: Any,
    ) -> ToolResponse:
        ...

    def get_api_metrics(self, component: str, time_window: dict[str, Any], **kwargs: Any) -> ToolResponse:
        ...

    def get_api_responses(self, component: str, time_window: dict[str, Any], **kwargs: Any) -> ToolResponse:
        ...

    def get_retry_history(self, component: str, time_window: dict[str, Any], **kwargs: Any) -> ToolResponse:
        ...

    def get_quota_history(self, component: str, time_window: dict[str, Any], **kwargs: Any) -> ToolResponse:
        ...

    def get_peer_consumer_health(
        self,
        component: str,
        peer_consumers: list[str],
        time_window: dict[str, Any],
        **kwargs: Any,
    ) -> ToolResponse:
        ...

    def get_provider_health(self, component: str, time_window: dict[str, Any], **kwargs: Any) -> ToolResponse:
        ...
