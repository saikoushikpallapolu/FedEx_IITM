"""One scoped alert, a fixed set of observations and a read-only connector port."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal, Protocol

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from ..failure_modules.api_failure import normalize as norm
from ..failure_modules.api_failure.contracts_stub import Evidence, ToolResponse
from ..failure_modules.api_failure.evidence_collector import (
    is_evidence_usable,
    response_to_evidence,
)


class Alert(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    alert_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,48}$")
    site: str = Field(pattern="^[A-Z]{3}$")
    run: str = Field(pattern=r"^[A-Za-z0-9_-]{1,48}$")
    observed_at: AwareDatetime
    signal: Literal[
        "tracking_lag",
        "missing_scans",
        "eta_delay",
        "exception_lag",
        "unknown",
        "data_lag",
    ] = "tracking_lag"
    threshold_min: int = Field(default=5, ge=1, le=1440)
    component: str = Field(default="tracking-view", pattern=r"^[a-z][a-z0-9-]{0,39}$")

    @property
    def window(self):
        return dict(
            start=(self.observed_at - timedelta(minutes=30)).isoformat(),
            end=self.observed_at.isoformat(),
        )


class Reader(Protocol):
    async def read(self, tool: str, alert: Alert) -> ToolResponse: ...


class Bundle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alert: Alert
    observations: dict[str, ToolResponse] = Field(max_length=32)

    async def read(self, tool, alert):
        if self.alert != alert:
            raise PermissionError()
        if tool not in self.observations:
            raise LookupError()
        return self.observations[tool]


# Project raw records onto typed columns before storage, model use or display.
# No arbitrary SQL, URLs, executable tool names or free-form log strings.
NUM = {
    "get_metrics": "lag_min affected_updates throughput baseline",
    "compare_runs": "prior_lag_min independent_lag_min completed_scans",
    "get_recent_errors": "throttled rejected_auth service_errors stalled_runs missing_fields query_errors cloud_timeouts evictions invalid_records crashes",
    "get_pipeline_history": "missed_starts queued_jobs",
    "get_schema_diff": "removed_required_fields incompatible_changes",
    "get_query_history": "arithmetic_errors failed_transforms",
    "get_cloud_health": "regional_errors affected_zones",
    "get_access_audit": "expired_keys denied_requests",
    "get_infrastructure": "workers_before workers_after pending_tasks",
    "get_quota_history": "previous_quota current_quota",
    "get_api_metrics": "request_rate baseline_request_rate",
    "get_retry_history": "retry_amplification_ratio",
    "get_quality_checks": "duplicate_events missing_scan_ids rejected_rows",
    "get_recent_changes": "version_before version_after changed_services commit_count",
    "get_code_health": "exceptions_new_version exceptions_previous_version",
    "get_peer_consumer_health": "affected_peers",
    "get_provider_health": "failed_probes total_probes",
    "get_api_responses": "",
    "get_dependencies": "",
}
TOOLS = {k: set(v.split()) for k, v in NUM.items()}
LABELS = {
    "get_metrics": "Tracking service metrics",
    "compare_runs": "Independent scan monitor",
    "get_recent_errors": "Processing errors",
    "get_dependencies": "Shipment data lineage",
    "get_pipeline_history": "Scheduler history",
    "get_schema_diff": "Scan contract changes",
    "get_query_history": "Transformation history",
    "get_cloud_health": "Cloud region health",
    "get_access_audit": "Credential audit",
    "get_infrastructure": "Worker capacity",
    "get_quota_history": "Provider quota history",
    "get_api_metrics": "Request volume",
    "get_retry_history": "Retry behavior",
    "get_quality_checks": "Scan quality",
    "get_recent_changes": "Deployment history",
    "get_code_health": "Release comparison",
    "get_peer_consumer_health": "Other consumers",
    "get_provider_health": "Provider probes",
    "get_api_responses": "API response codes",
}


class Link(BaseModel):
    source: str = Field(pattern="^[a-z][a-z0-9-]{0,39}$")
    target: str = Field(pattern="^[a-z][a-z0-9-]{0,39}$")
    status: Literal["confirmed", "assumed"] = "assumed"


def project(tool, raw, event_time=None):
    import math

    aliases = {
        "get_api_metrics": (norm.RATE_KEYS, norm.BASELINE_RATE_KEYS),
        "get_quota_history": (norm.PREV_QUOTA_KEYS, norm.CURR_QUOTA_KEYS),
        "get_retry_history": (norm.RETRY_AMP_KEYS,),
    }
    raw = raw.copy()
    for keys in aliases.get(tool, ()):
        present = [raw[k] for k in keys if k in raw]
        if present:
            if any(type(v) not in (int, float) or v != present[0] for v in present):
                raise ValueError("invalid or ambiguous measurement")
            raw[keys[0]] = present[0]
    if tool == "get_api_metrics" and raw.get("baseline_request_rate") == 0:
        raw.pop("baseline_request_rate")
    if tool in ("get_provider_health", "get_peer_consumer_health"):
        provider = tool == "get_provider_health"
        count, total = (
            ("failed_probes", "total_probes")
            if provider
            else ("affected_peers", "total_peers")
        )
        n, limit = raw.get(count), raw.get(total)
        if (
            type(n) is not int
            or n < 0
            or (
                (provider or total in raw)
                and (type(limit) is not int or not 0 < limit <= 1e12 or n > limit)
            )
        ):
            raise ValueError("inconsistent counts")
    data = {
        k: v
        for k, v in raw.items()
        if k in TOOLS[tool]
        and type(v) in (int, float)
        and 0 <= v <= 1e12
        and math.isfinite(v)
    }
    if tool == "get_dependencies":
        from datetime import timezone

        from .context import lineage

        return lineage(raw, event_time or datetime.now(timezone.utc))
    if tool in ("get_recent_errors", "compare_runs"):
        import hashlib

        counters = raw.get("counters", {})
        if not isinstance(counters, dict):
            raise ValueError("invalid counters")
        for key, v in list(counters.items())[:32]:
            if type(v) is int and 0 <= v <= 10**9:
                data["counter_" + hashlib.sha256(key.encode()).hexdigest()[:8]] = v
        if tool == "get_recent_errors":
            for key, v in list(raw.items())[:64]:
                if key not in TOOLS[tool] and type(v) is int and 0 < v <= 10**12:
                    # Keep only the presence of unknown top-level fields, never a raw ID.
                    data["counter_" + hashlib.sha256(key.encode()).hexdigest()[:8]] = 1
    if tool in ("get_api_responses", "get_api_metrics"):
        covered, codes, issues = norm.inspect_single_record_statuses(raw)
        if issues:
            raise ValueError("malformed HTTP observations")
        if tool == "get_api_responses" and covered:
            data["samples"] = [{"status_code": c} for c in sorted(codes)]
        if tool == "get_api_metrics":
            counts, _ = norm._extract_status_counts_from_dict(raw)
            if counts:
                data["status_counts"] = {str(k): v for k, v in counts.items()}
    if tool == "get_quota_history" and TOOLS[tool] <= data.keys():
        data["quota_reduced"] = data["previous_quota"] > data["current_quota"]
    if tool == "get_retry_history" and data:
        data["retry_storm"] = (
            data["retry_amplification_ratio"]
            >= norm.RETRY_AMPLIFICATION_RATIO_THRESHOLD
        )
    return data


def normalize(a: Alert, tool: str, r: ToolResponse, eid: str) -> Evidence:
    import re

    if tool not in TOOLS:
        raise PermissionError()
    if not (
        r.run == a.run
        and datetime.fromisoformat(str(r.time_window.get("start")))
        <= r.event_time
        <= datetime.fromisoformat(str(r.time_window.get("end")))
        and r.provenance.get("site") == a.site
        and r.source_ref
        and re.fullmatch("[a-z][a-z0-9-]{0,39}", r.component)
        and a.observed_at - timedelta(minutes=30) <= r.event_time <= a.observed_at
        and r.event_time <= r.captured_at <= a.observed_at + timedelta(minutes=1)
    ):
        raise ValueError("scope")
    uncertainty = float(r.provenance.get("clock_uncertainty_ms", 0))
    if not 0 <= uncertainty <= 60000:
        raise ValueError("clock")
    if (
        r.availability not in ("available", "denied", "missing", "timeout", "error")
        or r.freshness not in ("fresh", "stale", "unknown")
        or r.coverage not in ("complete", "partial", "unknown", "none")
    ):
        raise ValueError("status")
    import hashlib

    source = hashlib.sha256(r.source_ref.encode()).hexdigest()[:12]
    raw = project(tool, r.data, r.event_time) if is_evidence_usable(r) else {}
    if not raw and is_evidence_usable(r):
        raise ValueError("empty")
    clean = ToolResponse(
        source_ref=f"{tool}/{source}",
        component=r.component,
        run=a.run,
        time_window=a.window,
        availability=r.availability,
        coverage=r.coverage,
        freshness=r.freshness,
        event_time=r.event_time,
        captured_at=r.captured_at,
        data=raw,
        provenance={
            "site": a.site,
            "clock_uncertainty_ms": uncertainty,
            "source_id": source,
        },
    )
    return response_to_evidence(clean, evidence_id=eid, tool_name=tool)


class ConnectorReader:
    """Bind Person 1's registered async functions to this workflow. Never reflect on model output."""

    def __init__(self, functions):
        if set(functions) - set(TOOLS):
            raise ValueError("Unknown connector")
        self._tools = dict(functions)

    async def read(self, tool, alert):
        if tool not in TOOLS:
            raise PermissionError()
        if tool not in self._tools:
            raise LookupError()
        raw = await self._tools[tool](
            site=alert.site,
            run=alert.run,
            component=alert.component,
            time_window=alert.window,
        )
        return ToolResponse.model_validate(raw)
