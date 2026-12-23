"""Mechanisms predict quantitative evidence, independent of incident and scenario IDs."""

from dataclasses import dataclass
from typing import Callable

from ..failure_modules.api_failure.normalize import (
    REQUEST_RATE_SPIKE_RATIO,
    RETRY_AMPLIFICATION_RATIO_THRESHOLD,
    HTTP_5XX_CODES,
    KNOWN_API_FAULT_CODES,
    inspect_single_record_statuses,
)


@dataclass(frozen=True)
class Book:
    key: str
    domain: str
    title: str
    signal: str
    effect: str
    tests: dict[str, Callable]
    rival: str
    api_relation: str = ""

    @property
    def tools(self):
        return list(self.tests)


def positive(name):
    return lambda d: d[name] > 0


def status(*expected):
    def check(d):
        covered, codes, invalid = inspect_single_record_statuses(d)
        if invalid or not covered or not codes:
            raise ValueError("no HTTP coverage")
        if codes.intersection(expected):
            return True
        if any(c >= 400 and c not in KNOWN_API_FAULT_CODES for c in codes):
            raise ValueError("unclassified HTTP response")
        return False

    return check


API = {
    "get_api_responses": status(429),
    "get_retry_history": lambda d: (
        d["retry_amplification_ratio"] < RETRY_AMPLIFICATION_RATIO_THRESHOLD
    ),
}
BOOKS = [
    Book(
        "quota",
        "API",
        "A lower API quota blocked scan updates",
        "throttled",
        "Requests were rate limited",
        {
            "get_quota_history": lambda d: d["current_quota"] < d["previous_quota"],
            "get_api_metrics": lambda d: (
                status(429)(d) and d["request_rate"] <= d["baseline_request_rate"]
            ),
            **API,
            "get_peer_consumer_health": positive("affected_peers"),
        },
        "Demand surge or retry storm",
        "quota_reduced_caused_http_429",
    ),
    Book(
        "traffic",
        "API",
        "A surge in requests exceeded the existing quota",
        "throttled",
        "Requests were rate limited",
        {
            "get_api_metrics": lambda d: (
                d["request_rate"]
                > d["baseline_request_rate"] * REQUEST_RATE_SPIKE_RATIO
                and status(429)(d)
            ),
            "get_quota_history": lambda d: d["previous_quota"] == d["current_quota"],
            **API,
        },
        "Provider quota cut or retry storm",
        "request_rate_spike_exceeded_quota",
    ),
    Book(
        "provider",
        "API",
        "An upstream outage interrupted scan intake",
        "service_errors",
        "The provider returned server errors",
        {
            "get_provider_health": lambda d: (
                d["total_probes"] >= d["failed_probes"] > 0
            ),
            "get_api_responses": status(*HTTP_5XX_CODES),
            "get_peer_consumer_health": positive("affected_peers"),
            "get_api_metrics": status(*HTTP_5XX_CODES),
        },
        "Isolated client failure",
        "upstream_provider_degradation",
    ),
    Book(
        "pipeline",
        "Pipeline",
        "The scheduled scan import missed its start",
        "stalled_runs",
        "Import jobs stalled",
        {
            "get_pipeline_history": lambda d: (
                d["missed_starts"] > 0 and d["queued_jobs"] > 0
            ),
            "get_infrastructure": lambda d: (
                d["workers_after"] >= d["workers_before"] > 0
            ),
        },
        "Insufficient worker capacity",
    ),
    Book(
        "schema",
        "Schema",
        "A required field was removed",
        "missing_fields",
        "Records failed contract validation",
        {
            "get_schema_diff": lambda d: (
                d["removed_required_fields"] > 0 and d["incompatible_changes"] > 0
            ),
            "get_quality_checks": lambda d: d["missing_scan_ids"] == 0,
        },
        "Missing values in individual scans",
    ),
    Book(
        "sql",
        "SQL",
        "An arithmetic error stopped the transformation",
        "query_errors",
        "Processing queries failed",
        {
            "get_query_history": lambda d: (
                d["arithmetic_errors"] > 0 and d["failed_transforms"] > 0
            ),
            "get_schema_diff": lambda d: d["incompatible_changes"] == 0,
        },
        "Incompatible input schema",
    ),
    Book(
        "cloud",
        "GCP",
        "A regional messaging disruption delayed scans",
        "cloud_timeouts",
        "Queue reads timed out",
        {
            "get_cloud_health": lambda d: (
                d["regional_errors"] > 0 and d["affected_zones"] >= 1
            ),
            "get_access_audit": lambda d: d["denied_requests"] == 0,
        },
        "Publisher access failure",
    ),
    Book(
        "access",
        "Access",
        "Expired publisher credentials blocked scans",
        "rejected_auth",
        "The scan publisher received authorization errors",
        {
            "get_access_audit": lambda d: (
                d["expired_keys"] > 0 and d["denied_requests"] > 0
            ),
            "get_api_responses": status(401, 403),
            "get_provider_health": lambda d: (
                d["failed_probes"] == 0 and d["total_probes"] > 0
            ),
            "get_api_metrics": status(401, 403),
            "get_peer_consumer_health": lambda d: d["affected_peers"] == 0,
        },
        "Provider authentication outage",
        "auth_or_permission_failure",
    ),
    Book(
        "capacity",
        "Infrastructure",
        "A reduction in worker capacity left scans queued",
        "evictions",
        "Workers were evicted",
        {
            "get_infrastructure": lambda d: (
                d["workers_after"] < d["workers_before"] and d["pending_tasks"] > 0
            ),
            "get_pipeline_history": lambda d: d["missed_starts"] == 0,
        },
        "Missed scheduler start",
    ),
    Book(
        "quality",
        "Data quality",
        "Duplicate scan events triggered quarantine",
        "invalid_records",
        "Scan records were rejected",
        {
            "get_quality_checks": lambda d: (
                d["duplicate_events"] > 0 and d["rejected_rows"] > 0
            ),
            "get_schema_diff": lambda d: d["incompatible_changes"] == 0,
        },
        "Contract change",
    ),
    Book(
        "code",
        "Application",
        "A release regression crashed scan workers",
        "crashes",
        "Workers raised exceptions",
        {
            "get_recent_changes": lambda d: (
                d["version_before"] != d["version_after"] and d["changed_services"] > 0
            ),
            "get_code_health": lambda d: (
                d["exceptions_new_version"] > 0
                and d["exceptions_previous_version"] == 0
            ),
            "get_infrastructure": lambda d: (
                d["workers_after"] >= d["workers_before"] > 0
            ),
        },
        "Existing defect or insufficient workers",
    ),
]
INDEX = {b.key: b for b in BOOKS}


def evaluate(b, values):
    result = {}
    for name, predicate in b.tests.items():
        try:
            result[name] = "SUPPORTS" if predicate(values[name]) else "CONTRADICTS"
        except (KeyError, TypeError, ValueError):
            result[name] = "UNKNOWN"
    if (
        b.key in ("quota", "traffic")
        and "get_api_metrics" in values
        and "get_quota_history" in values
    ):
        q = values["get_quota_history"].get("current_quota")
        d = values["get_api_metrics"].get("request_rate")
        if (
            result.get("get_api_metrics") != "UNKNOWN"
            and q is not None
            and d is not None
            and d <= q
        ):
            result["get_api_metrics"] = "CONTRADICTS"
    return result


def propose(values):
    errors = values.get("get_recent_errors", {})
    active = [b.key for b in BOOKS if errors.get(b.signal, 0) > 0]
    # Secondary possibilities draw on related failures, even when the alert is unclassified.
    defaults = ["pipeline", "schema", "capacity", "code", "quota", "provider"]
    return active, list(dict.fromkeys(active + defaults))[: max(len(active), 4)]


def rank(keys, reads, preferences):
    """Prioritize reads separating the most candidates, discounted by cost and latency."""
    ranks = {}
    for name in dict.fromkeys(
        t for k in keys for t in INDEX[k].tools if t not in reads
    ):
        uses = sum(name in INDEX[k].tools for k in keys)
        separating = uses * (len(keys) - uses) + uses
        quality, latency, cost = (
            (0.9, 0.2, 0.3)
            if name in ("get_cloud_health", "get_provider_health")
            else (1, 0.1, 0.1)
        )
        ranks[name] = round(
            separating * quality / (1 + latency + cost)
            + (0.25 if name in preferences else 0),
            3,
        )
    return dict(sorted(ranks.items(), key=lambda x: -x[1]))
