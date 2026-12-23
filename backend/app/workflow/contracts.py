"""One scoped alert, a fixed set of observations and a read-only connector port."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal, Protocol

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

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
        "tracking_lag", "missing_scans", "eta_delay", "exception_lag", "unknown"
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
    "get_recent_changes": "version_before version_after changed_services",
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


def project(tool, raw):
    import math

    data = {
        k: v
        for k, v in raw.items()
        if k in TOOLS[tool]
        and type(v) in (int, float)
        and 0 <= v <= 1e12
        and math.isfinite(v)
    }
    if tool == "get_dependencies":
        links = [Link.model_validate(x).model_dump() for x in raw.get("edges", [])[:24]]
        data = {
            "edges": links,
            "nodes": sorted({x[k] for x in links for k in ("source", "target")}),
        }
    if tool == "get_api_responses":
        data["samples"] = [
            {"status_code": x["status_code"]}
            for x in raw.get("samples", [])[:12]
            if type(x.get("status_code")) is int and 100 <= x["status_code"] < 600
        ]
    if tool == "get_api_metrics":
        data["status_counts"] = {
            k: v
            for k, v in raw.get("status_counts", {}).items()
            if k in ("200", "429", "401", "403", "500", "503")
            and type(v) is int
            and 0 <= v < 1e12
        }
    if tool == "get_quota_history" and TOOLS[tool] <= data.keys():
        data["quota_reduced"] = data["previous_quota"] > data["current_quota"]
    if tool == "get_retry_history" and data:
        data["retry_storm"] = data["retry_amplification_ratio"] >= 2
    if tool == "get_peer_consumer_health" and data:
        data["peers"] = [
            dict(
                name="peer",
                status=("throttled" if data["affected_peers"] else "healthy"),
            )
        ]
    if tool == "get_provider_health" and "failed_probes" in data:
        data["provider_status"] = "major_outage" if data["failed_probes"] else "healthy"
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
    raw = project(tool, r.data) if is_evidence_usable(r) else {}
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
