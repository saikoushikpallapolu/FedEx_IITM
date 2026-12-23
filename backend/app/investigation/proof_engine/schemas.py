from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from backend.app.failure_modules.api_failure.contracts_stub import (
    Evidence,
    PredictionState,
    ensure_utc,
)


class IncidentContext(BaseModel):
    model_config = ConfigDict(extra="allow")

    incident_id: str
    failure_domain: str = "UNKNOWN"
    component: str = "unknown"
    target_service: str | None = None
    time_window: dict[str, Any] = Field(default_factory=dict)
    symptoms: list[dict[str, Any]] = Field(default_factory=list)
    description: str | None = None


class Hypothesis(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    title: str
    mechanism: str
    category: str = "open_alternative"
    component: str = "unknown"
    is_open_alternative: bool = False
    requires_corroboration: list[str] = Field(default_factory=list)
    # Optional integration contract populated by the trusted workflow only.
    observations: dict[str, PredictionState] = Field(default_factory=dict)
    ordered_ids: list[str] = Field(default_factory=list)
    unresolved_checks: list[str] = Field(default_factory=list)


class Prediction(BaseModel):
    model_config = ConfigDict(extra="allow")

    hypothesis_id: str
    prediction_id: str
    description: str
    expected_signal: str
    evidence_ids: list[str] = Field(default_factory=list)
    weakening_observation: str | None = None


class PredictionResult(BaseModel):
    hypothesis_id: str
    evidence_id: str
    state: PredictionState
    explanation: str
    evidence_ids: list[str] = Field(default_factory=list)


class DependencyNode(BaseModel):
    id: str
    label: str | None = None


class DependencyEdge(BaseModel):
    model_config = ConfigDict(extra="allow")

    source_component: str
    target_component: str
    direction: str = "upstream_to_downstream"
    evidence_source: str | None = None
    source_evidence_ids: list[str] = Field(default_factory=list)
    last_verified_at: datetime | None = None
    status: str = "CONFIRMED"


class DependencyGraphSnapshot(BaseModel):
    nodes: list[DependencyNode] = Field(default_factory=list)
    edges: list[DependencyEdge] = Field(default_factory=list)


class EvidenceMatrix(BaseModel):
    incident_id: str
    entries: dict[str, dict[str, PredictionResult]] = Field(default_factory=dict)
    hypotheses: list[str] = Field(default_factory=list)


class VerificationRequest(BaseModel):
    hypothesis_id: str
    mechanism: str
    incident_context: dict[str, Any] = Field(default_factory=dict)
    evidence_ids: list[str] = Field(default_factory=list)


class VerificationResult(BaseModel):
    performed: bool
    method: str
    status: str
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    rejected_rival_claims: list[str] = Field(default_factory=list)
    temporal_inconsistencies: list[str] = Field(default_factory=list)
    alternative_hypotheses: list[str] = Field(default_factory=list)
    recommended_checks: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GateStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"


class ProofGateResult(BaseModel):
    source_validity: GateStatus
    temporal_consistency: GateStatus
    causal_mechanism: GateStatus
    rival_explanations: GateStatus
    passed_gates: list[str] = Field(default_factory=list)
    failed_gates: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    final_gate_status: GateStatus


class ConfidenceResult(BaseModel):
    status: str
    score: None = None
    explanation: str


class CounterfactualResult(BaseModel):
    status: str
    method: str
    hypothesis_tested: str
    evidence_ids: list[str] = Field(default_factory=list)
    result: dict[str, Any] = Field(default_factory=dict)
    coverage: str
    limitations: list[str] = Field(default_factory=list)
    live_corroboration_status: str = "unverified"


class EvidenceCertificate(BaseModel):
    certificate_id: str
    incident_id: str
    evidence_ids: list[str] = Field(default_factory=list)
    claims: list[dict[str, Any]] = Field(default_factory=list)
    issued_at: datetime


class InvestigationReport(BaseModel):
    incident_id: str
    failure_domain: str
    status: str
    root_cause: str | None = None
    confidence: ConfidenceResult
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    causal_chain: list[str] = Field(default_factory=list)
    dependency_path: list[str] = Field(default_factory=list)
    proof_gates: ProofGateResult
    verification: VerificationResult
    counterfactual: CounterfactualResult | None = None
    rival_causes: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    invalid_citations: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    writes_executed: int = 0
    evidence_certificate: EvidenceCertificate


class EvidenceStore(Protocol):
    def save(self, evidence: Evidence) -> bool: ...
    def get(self, evidence_id: str) -> Evidence | None: ...
    def get_by_incident(self, incident_id: str) -> list[Evidence]: ...
    def get_by_component(self, component: str) -> list[Evidence]: ...
    def filter_by_time_window(self, start: datetime, end: datetime) -> list[Evidence]: ...
