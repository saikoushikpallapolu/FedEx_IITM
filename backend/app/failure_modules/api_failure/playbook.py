"""API failure domain playbook: scenarios, tool metadata, and check suggestions.

This playbook supplies likely evidence sources and discriminating checks ONLY.
It never hardcodes incident IDs, provider names, resource names, or diagnoses.
HTTP status codes suggest candidate mechanisms to test — they never determine
the final root cause.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .schemas import ToolDescriptor


@dataclass(frozen=True)
class FailureScenario:
    """Metadata describing one supported API failure scenario."""

    scenario_id: str
    title: str
    signal_indicators: tuple[str, ...]
    candidate_mechanisms: tuple[str, ...]
    recommended_tools: tuple[str, ...]
    discriminating_questions: tuple[str, ...]
    required_distinctions: tuple[str, ...] = field(default_factory=tuple)


SHARED_TOOL_DESCRIPTORS: tuple[ToolDescriptor, ...] = (
    ToolDescriptor(
        name="get_metrics",
        category="shared",
        description="Read-only service metrics (throughput, error rate, latency percentiles) for a time window.",
        estimated_latency_norm=0.15,
        estimated_cost_norm=0.1,
        source_quality=0.9,
        parameters=["component", "time_window"],
    ),
    ToolDescriptor(
        name="get_recent_errors",
        category="shared",
        description="Read-only recent error records and redacted log excerpts for a component.",
        estimated_latency_norm=0.25,
        estimated_cost_norm=0.15,
        source_quality=0.85,
        parameters=["component", "time_window"],
    ),
    ToolDescriptor(
        name="get_recent_changes",
        category="shared",
        description="Read-only deployment, configuration, and code change metadata in scope.",
        estimated_latency_norm=0.2,
        estimated_cost_norm=0.1,
        source_quality=0.85,
        parameters=["component", "time_window"],
    ),
    ToolDescriptor(
        name="get_dependencies",
        category="shared",
        description="Read-only snapshot from Relay's shared dependency graph (do not recreate graph locally).",
        estimated_latency_norm=0.1,
        estimated_cost_norm=0.05,
        source_quality=0.95,
        parameters=["component", "time_window"],
    ),
    ToolDescriptor(
        name="compare_runs",
        category="shared",
        description="Read-only comparison between the failing run and a comparable healthy baseline run.",
        estimated_latency_norm=0.25,
        estimated_cost_norm=0.15,
        source_quality=0.9,
        parameters=["component", "current_run", "baseline_run", "time_window"],
    ),
)

API_SPECIFIC_TOOL_DESCRIPTORS: tuple[ToolDescriptor, ...] = (
    ToolDescriptor(
        name="get_api_metrics",
        category="api_specific",
        description="Read-only API request rate, status-code counts (401/403/429/500/503), latency and timeout rates.",
        estimated_latency_norm=0.15,
        estimated_cost_norm=0.1,
        source_quality=0.95,
        parameters=["component", "time_window"],
    ),
    ToolDescriptor(
        name="get_api_responses",
        category="api_specific",
        description="Read-only redacted API response samples (status, headers, error codes, Retry-After, trace IDs).",
        estimated_latency_norm=0.25,
        estimated_cost_norm=0.15,
        source_quality=0.9,
        parameters=["component", "time_window"],
    ),
    ToolDescriptor(
        name="get_retry_history",
        category="api_specific",
        description="Read-only outbound retry counts, backoff configuration, and retry amplification ratios.",
        estimated_latency_norm=0.2,
        estimated_cost_norm=0.1,
        source_quality=0.9,
        parameters=["component", "time_window"],
    ),
    ToolDescriptor(
        name="get_quota_history",
        category="api_specific",
        description="Read-only historical quota/rate-limit ceiling changes over time.",
        estimated_latency_norm=0.2,
        estimated_cost_norm=0.15,
        source_quality=0.95,
        parameters=["component", "time_window"],
    ),
    ToolDescriptor(
        name="get_peer_consumer_health",
        category="api_specific",
        description="Read-only matched-control health and error rates for peer consumers calling the same API.",
        estimated_latency_norm=0.3,
        estimated_cost_norm=0.2,
        source_quality=0.92,
        parameters=["component", "peer_consumers", "time_window"],
    ),
    ToolDescriptor(
        name="get_provider_health",
        category="api_specific",
        description="Read-only external provider status/incident feed and endpoint reachability metadata.",
        estimated_latency_norm=0.3,
        estimated_cost_norm=0.2,
        source_quality=0.85,
        parameters=["component", "time_window"],
    ),
)

ALL_TOOL_DESCRIPTORS: dict[str, ToolDescriptor] = {
    desc.name: desc for desc in (*SHARED_TOOL_DESCRIPTORS, *API_SPECIFIC_TOOL_DESCRIPTORS)
}

DEFAULT_COLLECTION_ORDER: tuple[str, ...] = (
    "get_dependencies",
    "get_api_metrics",
    "get_api_responses",
    "get_quota_history",
    "get_retry_history",
    "get_peer_consumer_health",
    "get_provider_health",
    "get_recent_changes",
    "get_recent_errors",
    "get_metrics",
    "compare_runs",
)

SUPPORTED_SCENARIOS: tuple[FailureScenario, ...] = (
    FailureScenario(
        scenario_id="http_429_rate_limiting",
        title="HTTP 429 – Rate Limiting",
        signal_indicators=("429", "too many requests", "rate_limit", "throttl", "quota"),
        candidate_mechanisms=("rate_limit_quota", "rate_limit_traffic", "retry_amplification", "open_alternative"),
        recommended_tools=(
            "get_api_metrics",
            "get_api_responses",
            "get_quota_history",
            "get_retry_history",
            "get_peer_consumer_health",
            "get_recent_changes",
        ),
        discriminating_questions=(
            "Did the provider quota ceiling decrease prior to the 429 spike?",
            "Did our own outbound request rate increase relative to baseline?",
            "Are unchanged peer consumers also seeing HTTP 429?",
            "Did retries amplify effective outbound traffic?",
        ),
        required_distinctions=(
            "quota_reduction_vs_request_rate_increase",
            "genuine_throttling_vs_retry_amplification",
            "shared_upstream_vs_local_regression",
        ),
    ),
    FailureScenario(
        scenario_id="http_500_internal_error",
        title="HTTP 500 – Internal Server Errors",
        signal_indicators=("500", "internal server error", "server_error"),
        candidate_mechanisms=("provider_outage", "deployment_regression", "external_dependency", "open_alternative"),
        recommended_tools=(
            "get_api_metrics",
            "get_api_responses",
            "get_provider_health",
            "get_peer_consumer_health",
            "get_recent_changes",
            "get_recent_errors",
        ),
        discriminating_questions=(
            "Are peer consumers also seeing HTTP 500 errors?",
            "Does provider health report internal errors or degradation?",
            "Did a relevant payload/endpoint change deploy immediately before the errors?",
        ),
        required_distinctions=("provider_outage_vs_local_regression", "relevant_vs_coincidental_deployment"),
    ),
    FailureScenario(
        scenario_id="http_503_service_unavailable",
        title="HTTP 503 – Service Unavailable",
        signal_indicators=("503", "service unavailable", "unavailable", "overload", "bad gateway"),
        candidate_mechanisms=("provider_outage", "external_dependency", "local_network_dns", "open_alternative"),
        recommended_tools=(
            "get_api_metrics",
            "get_api_responses",
            "get_provider_health",
            "get_peer_consumer_health",
            "get_retry_history",
            "get_recent_changes",
        ),
        discriminating_questions=(
            "Does provider status show outage or overload?",
            "Are requests reaching the provider or failing locally before upstream?",
            "Are peer consumers equally affected?",
        ),
        required_distinctions=("provider_outage_vs_local_network_dns",),
    ),
    FailureScenario(
        scenario_id="request_timeouts",
        title="Request Timeouts",
        signal_indicators=("timeout", "timed out", "deadline exceeded", "connect_timeout", "read_timeout"),
        candidate_mechanisms=("provider_outage", "local_network_dns", "timeout_saturation", "retry_amplification", "open_alternative"),
        recommended_tools=(
            "get_api_metrics",
            "get_api_responses",
            "get_provider_health",
            "get_peer_consumer_health",
            "get_retry_history",
            "get_recent_changes",
        ),
        discriminating_questions=(
            "Are timeouts occurring at DNS/TCP connect (local) or waiting for upstream response?",
            "Did timeout settings or concurrency limits change recently?",
            "Are peer consumers experiencing timeouts to the same endpoint?",
        ),
        required_distinctions=("provider_outage_vs_local_network_dns", "timeout_config_vs_upstream_stall"),
    ),
    FailureScenario(
        scenario_id="high_latency",
        title="Abnormally High Latency",
        signal_indicators=("latency", "slow", "p95", "p99", "duration", "degraded_response_time"),
        candidate_mechanisms=("high_latency", "provider_outage", "retry_amplification", "local_network_dns", "open_alternative"),
        recommended_tools=(
            "get_api_metrics",
            "get_metrics",
            "get_retry_history",
            "get_peer_consumer_health",
            "get_provider_health",
            "compare_runs",
        ),
        discriminating_questions=(
            "Is latency elevated without HTTP errors?",
            "Are retries inflating end-to-end request duration?",
            "Do peer consumers experience elevated latency on the same upstream?",
        ),
        required_distinctions=("upstream_latency_vs_local_bottleneck", "high_latency_vs_retry_delay"),
    ),
    FailureScenario(
        scenario_id="http_401_403_auth",
        title="HTTP 401/403 – Authentication and Permission Failures",
        signal_indicators=("401", "403", "unauthorized", "forbidden", "auth", "permission", "expired", "token"),
        candidate_mechanisms=("credential_or_permission", "provider_auth_issue", "deployment_regression", "open_alternative"),
        recommended_tools=(
            "get_api_metrics",
            "get_api_responses",
            "get_recent_changes",
            "get_peer_consumer_health",
            "get_provider_health",
            "compare_runs",
        ),
        discriminating_questions=(
            "Did credentials expire, rotate, or lose scoped permissions before the 401/403 spike?",
            "Are peer consumers using separate credentials also receiving 401/403?",
            "Is the provider reporting an identity/auth service incident?",
        ),
        required_distinctions=("credential_expiry_or_perm_vs_provider_auth",),
    ),
    FailureScenario(
        scenario_id="external_dependency_failure",
        title="External Dependency Failures",
        signal_indicators=("dependency", "upstream", "downstream", "external", "third_party", "502", "504"),
        candidate_mechanisms=("external_dependency", "provider_outage", "local_network_dns", "open_alternative"),
        recommended_tools=(
            "get_dependencies",
            "get_provider_health",
            "get_peer_consumer_health",
            "get_api_metrics",
            "get_api_responses",
            "get_recent_errors",
        ),
        discriminating_questions=(
            "Is there a confirmed dependency path from the failing upstream to the affected component?",
            "Are sibling consumers on the same dependency affected?",
        ),
        required_distinctions=("confirmed_vs_assumed_dependency_path",),
    ),
    FailureScenario(
        scenario_id="retry_amplification",
        title="Excessive Retries and Retry Amplification",
        signal_indicators=("retry", "retries", "amplification", "backoff", "storm", "retry_count"),
        candidate_mechanisms=("retry_amplification", "rate_limit_quota", "rate_limit_traffic", "open_alternative"),
        recommended_tools=(
            "get_retry_history",
            "get_api_metrics",
            "get_quota_history",
            "get_recent_changes",
            "compare_runs",
            "get_peer_consumer_health",
        ),
        discriminating_questions=(
            "Did the retry-to-original-request ratio spike ahead of or during throttling?",
            "Did retry/backoff configuration change recently?",
            "Did inbound demand stay flat while outbound calls surged?",
        ),
        required_distinctions=("genuine_throttling_vs_retry_amplification",),
    ),
    FailureScenario(
        scenario_id="connectivity_dns_failure",
        title="Connectivity and DNS-Related Failures",
        signal_indicators=("dns", "nxdomain", "connection refused", "unreachable", "network", "tls", "socket", "econnreset"),
        candidate_mechanisms=("local_network_dns", "provider_outage", "deployment_regression", "open_alternative"),
        recommended_tools=(
            "get_api_responses",
            "get_recent_errors",
            "get_provider_health",
            "get_peer_consumer_health",
            "get_recent_changes",
            "get_api_metrics",
        ),
        discriminating_questions=(
            "Do errors indicate DNS resolution, TCP connect, or TLS failures prior to HTTP response?",
            "Is the provider healthy for external peer consumers?",
            "Did a network/egress/DNS config change occur recently?",
        ),
        required_distinctions=("provider_outage_vs_local_network_dns",),
    ),
)

API_SYMPTOM_KEYWORDS: tuple[str, ...] = (
    "429",
    "401",
    "403",
    "500",
    "502",
    "503",
    "504",
    "api",
    "http",
    "rate",
    "quota",
    "throttl",
    "timeout",
    "latency",
    "slow",
    "retry",
    "dns",
    "network",
    "connection",
    "auth",
    "unauthorized",
    "forbidden",
    "dependency",
    "upstream",
    "throughput",
    "freshness",
)

NON_API_SYMPTOM_KEYWORDS: tuple[str, ...] = (
    "schema",
    "column",
    "sql",
    "syntax",
    "transform",
    "transformation",
    "null constraint",
    "duplicate key",
    "type mismatch",
    "missing field",
    "migration",
    "bigquery",
    "dbt",
    "table not found",
)


def compute_tool_priority_score(
    tool_name: str,
    *,
    rival_pairs_separated: int,
) -> float:
    """Compute Relay's tool ranking score: `(D * Q) / (1 + L + C)`."""
    desc = ALL_TOOL_DESCRIPTORS.get(tool_name)
    if desc is None:
        return 0.0
    d = max(0, rival_pairs_separated)
    return round((d * desc.source_quality) / (1.0 + desc.estimated_latency_norm + desc.estimated_cost_norm), 4)


def match_scenarios(symptom_text: str) -> list[FailureScenario]:
    """Identify candidate scenarios suggested by symptom descriptions.

    Matching is purely used to prioritize checks and candidate hypotheses —
    never to force a diagnosis.
    """
    text = symptom_text.lower()
    matched: list[FailureScenario] = []
    for scenario in SUPPORTED_SCENARIOS:
        if any(indicator in text for indicator in scenario.signal_indicators):
            matched.append(scenario)
    return matched


def is_api_related_symptom(symptom: dict[str, object]) -> bool:
    """Return True if a symptom is plausibly in the API failure domain.

    Compound-incident rule: symptoms explicitly indicating schema, SQL, or
    transformation errors remain separate as unexplained symptoms unless they
    are strictly API-layer failures.
    """
    combined = " ".join(
        str(symptom.get(k, "")) for k in ("symptom_type", "type", "description", "component", "domain")
    ).lower()
    domain = str(symptom.get("domain", "")).lower()
    if domain in {"schema", "sql", "transformation", "data_quality", "database_schema"}:
        return False
    if domain in {"api", "api_failure", "api_rate_limit", "network", "auth"}:
        return True
    has_non_api = any(kw in combined for kw in NON_API_SYMPTOM_KEYWORDS)
    has_api = any(kw in combined for kw in API_SYMPTOM_KEYWORDS)
    if has_non_api and not has_api:
        return False
    if has_non_api and has_api:
        # e.g. "API schema mismatch" / "SQL transform failed with missing column"
        # Treat as non-API unless an explicit HTTP/rate/timeout/auth failure code is present.
        explicit_api_fault = any(kw in combined for kw in ("429", "401", "403", "500", "503", "timeout", "dns"))
        return explicit_api_fault
    return has_api
