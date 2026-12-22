"""Typed Pydantic schemas for the API failure investigation module."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .contracts_stub import Evidence, PredictionState


class VerificationStatus(str, Enum):
    """Allowed statuses for isolated verification adapters."""

    PERFORMED = "performed"
    UNSUPPORTED = "unsupported"
    UNSAFE = "unsafe"
    UNAVAILABLE = "unavailable"


class ToolDescriptor(BaseModel):
    """Metadata describing a read-only tool exposed to Relay's shared registry."""

    name: str
    category: str = Field(description="'shared' or 'api_specific'.")
    description: str
    read_only: bool = True
    estimated_latency_norm: float = Field(default=0.2, ge=0.0)
    estimated_cost_norm: float = Field(default=0.1, ge=0.0)
    source_quality: float = Field(default=0.8, ge=0.0, le=1.0)
    parameters: list[str] = Field(default_factory=list)


class Prediction(BaseModel):
    """A testable prediction attached to a candidate hypothesis."""

    prediction_id: str
    description: str
    expected_signal: str
    required_tools: list[str] = Field(default_factory=list)
    weakening_observation: str | None = None
    is_critical: bool = True


class Hypothesis(BaseModel):
    """A competing candidate mechanism with testable predictions."""

    id: str
    title: str
    mechanism: str
    category: str = Field(
        description=(
            "One of: rate_limit_quota, rate_limit_traffic, retry_amplification, "
            "provider_outage, local_network_dns, timeout_saturation, high_latency, "
            "credential_or_permission, provider_auth_issue, deployment_regression, "
            "coincidental_deployment, external_dependency, open_alternative."
        )
    )
    component: str
    is_open_alternative: bool = False
    requires_corroboration: list[str] = Field(default_factory=list)
    predictions: list[Prediction] = Field(default_factory=list)
    required_tools: list[str] = Field(default_factory=list)
    status_note: str | None = None


class PredictionResult(BaseModel):
    """Evaluation of a single hypothesis prediction against retrieved evidence."""

    hypothesis_id: str
    prediction_id: str
    evidence_ids: list[str] = Field(default_factory=list)
    state: PredictionState
    explanation: str
    is_contradiction: bool = False
    uncertainty_reason: str | None = None


class CausalEdge(BaseModel):
    """Candidate causal link supplied to Relay's central proof gate."""

    source: str
    target: str
    relation: str
    evidence_ids: list[str] = Field(default_factory=list)
    temporal_order: str = Field(
        default="unknown",
        description="'confirmed_precedes', 'unordered_overlap', 'trace_ordered', 'violated', or 'unknown'.",
    )
    dependency_status: str = Field(
        default="unknown",
        description="'confirmed', 'assumed', 'missing', or 'unknown'.",
    )
    corroborated: bool = False
    notes: str | None = None


class SymptomRecord(BaseModel):
    """Structured symptom classification for explained vs unexplained separation."""

    id: str
    component: str
    symptom_type: str
    description: str
    observed_at: datetime | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    hypothesis_ids: list[str] = Field(default_factory=list)
    reason: str | None = None


class MissingEvidenceItem(BaseModel):
    """Explicit gap describing unavailable, denied, stale, or incomplete evidence."""

    tool_name: str
    component: str
    reason: str
    availability: str
    freshness: str = "unknown"
    coverage: str = "none"
    affects_hypotheses: list[str] = Field(default_factory=list)


class ToolCallRecord(BaseModel):
    """Audit record for a single read-only tool invocation."""

    tool_name: str
    redacted_arguments: dict[str, Any] = Field(default_factory=dict)
    status: str = Field(
        description="'ok', 'denied', 'missing', 'unsupported', 'timeout', 'error', 'budget_exhausted', 'partial'."
    )
    duration_ms: float = 0.0
    retries: int = 0
    evidence_ids: list[str] = Field(default_factory=list)
    error: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class VerificationRequest(BaseModel):
    """Input to the optional isolated API verification adapter."""

    hypothesis_id: str
    mechanism: str
    predicted_observation: str
    target_scope: str
    available_artifacts: dict[str, Any] = Field(default_factory=dict)
    permitted_methods: list[str] = Field(
        default_factory=lambda: ["redacted_response_replay", "quota_retry_simulation"]
    )
    live_evidence_ids: list[str] = Field(default_factory=list)


class VerificationResult(BaseModel):
    """Output from the optional isolated verification adapter."""

    method: str
    status: VerificationStatus
    evidence_ids: list[str] = Field(default_factory=list)
    coverage: str
    limitations: list[str] = Field(default_factory=list)
    reproduced_mechanism: bool | None = None
    live_corroboration: str = Field(
        default="unverified",
        description=(
            "Whether live incident evidence independently corroborates the simulated mechanism. "
            "A replay alone can NEVER establish that the mechanism occurred in a live incident."
        ),
    )


class LLMUsageRecord(BaseModel):
    """Audit record of an LLM call without exposing secrets or raw PII."""

    provider: str
    model: str
    purpose: str
    prompt_template_id: str
    prompt_sha256: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    calls: int = 1
    retries: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    duration_ms: float = 0.0
    status: str = "ok"
    error: str | None = None


class ApiFailureFindings(BaseModel):
    """Structured output returned by the API failure module to Relay's Proof Loop.

    This module intentionally does NOT assign final global incident confidence
    or execute Relay's central four proof gates.
    """

    model_config = ConfigDict(extra="forbid")

    incident_id: str
    failure_domain: str = "API_FAILURE"
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    prediction_results: list[PredictionResult] = Field(default_factory=list)
    candidate_causal_edges: list[CausalEdge] = Field(default_factory=list)
    missing_evidence: list[MissingEvidenceItem] = Field(default_factory=list)
    unresolved_alternatives: list[str] = Field(default_factory=list)
    explained_symptoms: list[SymptomRecord] = Field(default_factory=list)
    unexplained_symptoms: list[SymptomRecord] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    verification_results: list[VerificationResult] = Field(default_factory=list)
    llm_usage: list[LLMUsageRecord] = Field(default_factory=list)
    invalid_citations: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
