"""Local telemetry generator. Scenario controls are never part of an investigator request."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from .contracts import TOOLS, Alert, Bundle, ToolResponse

HUBS = {
    "MEM": "Memphis",
    "IND": "Indianapolis",
    "CDG": "Paris",
    "DEL": "Delhi",
    "SIN": "Singapore",
}
SCENARIOS = {
    "quota": (
        "Provider quota cut",
        "API",
        "Fewer scan events reach the tracking service.",
    ),
    "burst": ("Request surge", "API", "Requests surge past a stable quota."),
    "outage": (
        "Upstream outage",
        "API",
        "A dependency returns 503s to multiple consumers.",
    ),
    "pipeline": (
        "Missed scan import",
        "Pipeline",
        "Scheduled hub imports stop starting.",
    ),
    "schema": (
        "Missing scan field",
        "Schema",
        "The incoming scan contract drops a required field.",
    ),
    "sql": (
        "ETA calculation error",
        "SQL",
        "A transformation fails during delivery estimate refresh.",
    ),
    "cloud": (
        "Regional queue disruption",
        "GCP",
        "Regional messaging probes and consumers time out.",
    ),
    "auth": (
        "Expired credentials",
        "Access",
        "The scan publisher loses access to its upstream service.",
    ),
    "infra": (
        "Worker capacity cut",
        "Infrastructure",
        "Reduced capacity leaves scan jobs waiting.",
    ),
    "quality": (
        "Duplicate scan events",
        "Data quality",
        "Duplicate events are quarantined at ingestion.",
    ),
    "code": (
        "Tracking release regression",
        "Code",
        "Only workers on the new version crash.",
    ),
    "compound": (
        "Two simultaneous faults",
        "Compound",
        "A quota change and a scan contract break overlap.",
    ),
    "late": (
        "Misleading quota change",
        "Challenge",
        "A quota change occurs after throttling begins.",
    ),
    "unknown": (
        "Unfamiliar failure",
        "Challenge",
        "Tracking lags without a known error signature.",
    ),
    "healthy": (
        "Stale monitor alert",
        "Control",
        "Two independent sources show current tracking data.",
    ),
    "zero": (
        "No throttling",
        "Control",
        "Tracking is stale despite successful API responses.",
    ),
}


def simulate(case="quota", site="MEM", withhold=False, volume=1840):
    if case not in SCENARIOS or site not in HUBS:
        raise ValueError("Unknown simulation")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    a = Alert(
        alert_id="ALT-" + uuid4().hex[:8],
        site=site,
        run="batch-" + uuid4().hex[:8],
        observed_at=now,
        signal={
            "sql": "eta_delay",
            "pipeline": "missing_scans",
            "quality": "exception_lag",
        }.get(case, "tracking_lag"),
    )
    obs = {}
    sources = {
        "pipeline_history": "import-scheduler",
        "schema_diff": "scan-contract",
        "query_history": "eta-transform",
        "cloud_health": "regional-queue",
        "access_audit": "publisher-identity",
        "infrastructure": "worker-pool",
        "quality_checks": "scan-validation",
        "recent_changes": "worker-release",
        "code_health": "worker-release",
    }

    def emit(name, component, ago, **values):
        key = "get_" + name if name != "compare_runs" else name
        obs[key] = ToolResponse(
            source_ref="demo/" + key,
            component=sources.get(name, component),
            run=a.run,
            time_window=a.window,
            event_time=now - timedelta(minutes=ago),
            captured_at=now,
            provenance={"site": site},
            data=values,
        )

    good = case == "healthy"
    demand = 16000 if case == "burst" else 10000
    quota = 2000 if case in ("quota", "compound", "late") else 10000
    throttled = max(0, demand - quota)
    failed = case == "outage"
    auth = case == "auth"
    errors = dict.fromkeys(TOOLS["get_recent_errors"], 0)
    errors.update(
        throttled=throttled,
        rejected_auth=420 if auth else 0,
        service_errors=800 if failed else 0,
        stalled_runs=3 if case == "pipeline" else 0,
        missing_fields=1 if case in ("schema", "compound") else 0,
        query_errors=94 if case == "sql" else 0,
        cloud_timeouts=500 if case == "cloud" else 0,
        evictions=4 if case == "infra" else 0,
        invalid_records=380 if case == "quality" else 0,
        crashes=36 if case == "code" else 0,
    )
    emit(
        "metrics",
        a.component,
        1,
        lag_min=1 if good else 14,
        affected_updates=0 if good else volume,
        throughput=10000 if good else 2000,
        baseline=10000,
    )
    emit(
        "compare_runs",
        "scan-monitor",
        0,
        prior_lag_min=1,
        independent_lag_min=1 if good else 13,
        completed_scans=10000,
    )
    emit("recent_errors", "scan-ingest", 16, **errors)
    links = [
        ("scan-feed", "scan-ingest"),
        *((name, "scan-ingest") for name in dict.fromkeys(sources.values())),
        ("scan-ingest", "tracking-view"),
        ("tracking-view", "customer-notifications"),
        ("tracking-view", "delivery-estimates"),
    ]
    emit(
        "dependencies",
        "lineage",
        22,
        edges=[dict(source=x, target=y, status="confirmed") for x, y in links],
    )
    emit(
        "pipeline_history",
        "scan-feed",
        18,
        missed_starts=errors["stalled_runs"],
        queued_jobs=errors["stalled_runs"] * 2,
    )
    emit(
        "schema_diff",
        "scan-feed",
        20,
        removed_required_fields=errors["missing_fields"],
        incompatible_changes=errors["missing_fields"],
    )
    emit(
        "query_history",
        "scan-feed",
        19,
        arithmetic_errors=errors["query_errors"],
        failed_transforms=int(case == "sql"),
    )
    emit(
        "cloud_health",
        "scan-feed",
        19,
        regional_errors=errors["cloud_timeouts"],
        affected_zones=2 if case == "cloud" else 0,
    )
    emit(
        "access_audit",
        "scan-feed",
        20,
        expired_keys=int(auth),
        denied_requests=errors["rejected_auth"],
    )
    emit(
        "infrastructure",
        "scan-feed",
        18,
        workers_before=12,
        workers_after=3 if case == "infra" else 12,
        pending_tasks=245 if case == "infra" else 0,
    )
    emit(
        "quality_checks",
        "scan-feed",
        17,
        duplicate_events=errors["invalid_records"],
        rejected_rows=errors["invalid_records"],
        missing_scan_ids=0,
    )
    emit(
        "recent_changes",
        "scan-feed",
        21,
        version_before=41,
        version_after=42,
        changed_services=1,
    )
    emit(
        "code_health",
        "scan-feed",
        18,
        exceptions_new_version=errors["crashes"],
        exceptions_previous_version=0,
    )
    emit(
        "quota_history",
        "scan-feed",
        10 if case == "late" else 21,
        previous_quota=10000,
        current_quota=quota,
    )
    if withhold:
        obs["get_quota_history"].data = {}
        obs["get_quota_history"].event_time = now
        obs["get_quota_history"].availability = "denied"
        obs["get_quota_history"].coverage = "none"
    emit(
        "api_metrics",
        "scan-feed",
        18,
        request_rate=demand,
        baseline_request_rate=10000,
        status_counts={
            "200": demand
            - throttled
            - errors["service_errors"]
            - errors["rejected_auth"],
            "429": throttled,
            "503": errors["service_errors"],
            "401": errors["rejected_auth"],
        },
    )
    emit(
        "api_responses",
        "scan-ingest",
        16,
        samples=[
            {
                "status_code": 429
                if throttled
                else 503
                if failed
                else 401
                if auth
                else 200
            }
        ],
    )
    emit(
        "provider_health",
        "scan-feed",
        19,
        failed_probes=9 if failed else 0,
        total_probes=10,
    )
    emit(
        "peer_consumer_health",
        "scan-feed",
        16,
        affected_peers=2 if failed or quota < 10000 else 0,
    )
    emit("retry_history", "scan-feed", 17, retry_amplification_ratio=1.0)
    return Bundle(alert=a, observations=obs)
