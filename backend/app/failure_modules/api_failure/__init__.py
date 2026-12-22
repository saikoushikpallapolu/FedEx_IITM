"""Relay API Failures, Rate Limits & Dependency Issues investigation module.

This package is a reusable backend library invoked by Relay's central LangGraph
workflow. It is NOT a standalone application, agent loop, or proof gate.
"""

from .analyzer import analyze_api_failure, evaluate_collected_evidence
from .contracts_stub import (
    ApiConnectorProtocol,
    BudgetContext,
    ConfidenceStatus,
    DependencyEdge,
    DependencyGraphSnapshot,
    Evidence,
    IncidentContext,
    LLMClient,
    PredictionState,
    ToolResponse,
)
from .evidence_collector import (
    CollectedEvidenceBundle,
    collect_api_evidence,
    compare_event_order,
    is_evidence_usable,
)
from .hypotheses import generate_competing_hypotheses
from .llm import FakeLLM, GeminiAdapter, validate_evidence_ids
from .playbook import (
    API_SPECIFIC_TOOL_DESCRIPTORS,
    SHARED_TOOL_DESCRIPTORS,
    SUPPORTED_SCENARIOS,
    compute_tool_priority_score,
)
from .redaction import (
    detect_prompt_injection,
    frame_untrusted_data,
    mask_url,
    redact_string,
    redact_tool_arguments,
    redact_value,
)
from .schemas import (
    ApiFailureFindings,
    CausalEdge,
    Hypothesis,
    LLMUsageRecord,
    MissingEvidenceItem,
    Prediction,
    PredictionResult,
    SymptomRecord,
    ToolCallRecord,
    ToolDescriptor,
    VerificationRequest,
    VerificationResult,
    VerificationStatus,
)
from .tools import TOOL_REGISTRY, get_tool_descriptors
from .verification import run_isolated_verification

__all__ = [
    "API_SPECIFIC_TOOL_DESCRIPTORS",
    "ApiConnectorProtocol",
    "ApiFailureFindings",
    "BudgetContext",
    "CausalEdge",
    "CollectedEvidenceBundle",
    "ConfidenceStatus",
    "DependencyEdge",
    "DependencyGraphSnapshot",
    "Evidence",
    "FakeLLM",
    "GeminiAdapter",
    "Hypothesis",
    "IncidentContext",
    "LLMClient",
    "LLMUsageRecord",
    "MissingEvidenceItem",
    "Prediction",
    "PredictionResult",
    "PredictionState",
    "SHARED_TOOL_DESCRIPTORS",
    "SUPPORTED_SCENARIOS",
    "SymptomRecord",
    "TOOL_REGISTRY",
    "ToolCallRecord",
    "ToolDescriptor",
    "ToolResponse",
    "VerificationRequest",
    "VerificationResult",
    "VerificationStatus",
    "analyze_api_failure",
    "collect_api_evidence",
    "compare_event_order",
    "compute_tool_priority_score",
    "detect_prompt_injection",
    "evaluate_collected_evidence",
    "frame_untrusted_data",
    "generate_competing_hypotheses",
    "get_tool_descriptors",
    "is_evidence_usable",
    "mask_url",
    "redact_string",
    "redact_tool_arguments",
    "redact_value",
    "run_isolated_verification",
    "validate_evidence_ids",
]
