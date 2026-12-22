"""Deterministic evidence collection, UTC normalization, deduplication, and ordering."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from .contracts_stub import (
    BudgetContext,
    DependencyGraphSnapshot,
    Evidence,
    IncidentContext,
    ToolResponse,
    ensure_utc,
)
from .playbook import DEFAULT_COLLECTION_ORDER
from .redaction import detect_prompt_injection, redact_value
from .schemas import MissingEvidenceItem, ToolCallRecord
from .tools import TOOL_REGISTRY


@dataclass
class CollectedEvidenceBundle:
    """Output of deterministic evidence collection for one investigation pass."""

    evidence: list[Evidence] = field(default_factory=list)
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    missing_evidence: list[MissingEvidenceItem] = field(default_factory=list)
    dependency_graph: DependencyGraphSnapshot | None = None
    warnings: list[str] = field(default_factory=list)
    evidence_by_tool: dict[str, list[Evidence]] = field(default_factory=dict)


def _fingerprint(response: ToolResponse) -> str:
    """Create a deduplication fingerprint using source_event_id or scoped hash."""
    source_event_id = response.provenance.get("source_event_id")
    if source_event_id:
        return f"event:{response.source_ref}:{source_event_id}"
    payload = {
        "source_ref": response.source_ref,
        "component": response.component,
        "run": response.run,
        "event_time": ensure_utc(response.event_time).isoformat(),
        "availability": response.availability,
        "data": response.data,
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    return f"fp:{digest[:24]}"


def _contains_directive_text(obj: Any) -> bool:
    """Recursively scan redacted data for prompt-injection phrasing."""
    if isinstance(obj, str):
        return detect_prompt_injection(obj)
    if isinstance(obj, dict):
        return any(_contains_directive_text(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_contains_directive_text(item) for item in obj)
    return False


def is_evidence_usable(ev: Evidence, *, allow_partial: bool = False) -> bool:
    """Return True only when evidence is valid, fresh, available, and covered.

    Relay hard rule: denied, missing, stale, unsupported, error, timeout, or
    uncovered observations MUST be treated as UNKNOWN (never healthy).
    """
    if ev.availability.lower() != "available":
        return False
    if ev.freshness.lower() != "fresh":
        return False
    coverage = ev.coverage.lower()
    if coverage == "complete":
        return True
    if allow_partial and coverage == "partial":
        return True
    return False


def unknown_reason(ev: Evidence) -> str | None:
    """Explain why an Evidence record must be treated as UNKNOWN, if applicable."""
    reasons: list[str] = []
    if ev.availability.lower() != "available":
        reasons.append(f"availability={ev.availability}")
    if ev.freshness.lower() != "fresh":
        reasons.append(f"freshness={ev.freshness}")
    if ev.coverage.lower() not in {"complete"}:
        reasons.append(f"coverage={ev.coverage}")
    return "; ".join(reasons) if reasons else None


def compare_event_order(earlier: Evidence, later: Evidence) -> str:
    """Compare two evidence records accounting for UTC clock uncertainty.

    Returns one of:
    - 'trace_ordered': shared trace establishes order explicitly
    - 'confirmed_precedes': earlier + uncertainty strictly precedes later - uncertainty
    - 'unordered_overlap': uncertainty intervals overlap
    - 'violated': later strictly precedes earlier
    - 'unknown': timestamps unavailable
    """
    # Check explicit trace ordering when available.
    e_trace = earlier.provenance.get("trace_id")
    l_trace = later.provenance.get("trace_id")
    e_seq = earlier.provenance.get("trace_span_order")
    l_seq = later.provenance.get("trace_span_order")
    if e_trace and l_trace and e_trace == l_trace and e_seq is not None and l_seq is not None:
        if e_seq < l_seq:
            return "trace_ordered"
        if e_seq > l_seq:
            return "violated"
        return "unordered_overlap"

    t1 = ensure_utc(earlier.event_time)
    t2 = ensure_utc(later.event_time)
    u1_ms = float(earlier.provenance.get("clock_uncertainty_ms", 0) or 0)
    u2_ms = float(later.provenance.get("clock_uncertainty_ms", 0) or 0)

    e_max = t1 + timedelta(milliseconds=max(0.0, u1_ms))
    l_min = t2 - timedelta(milliseconds=max(0.0, u2_ms))
    e_min = t1 - timedelta(milliseconds=max(0.0, u1_ms))
    l_max = t2 + timedelta(milliseconds=max(0.0, u2_ms))

    if e_max < l_min:
        return "confirmed_precedes"
    if l_max < e_min:
        return "violated"
    return "unordered_overlap"


def response_to_evidence(
    response: ToolResponse,
    *,
    evidence_id: str,
    tool_name: str,
) -> Evidence:
    """Convert a sanitized `ToolResponse` into Relay's `Evidence` contract."""
    event_time_utc = ensure_utc(response.event_time)
    captured_at_utc = ensure_utc(response.captured_at)
    redacted_data = redact_value(response.data, mask_pii=True)
    if not isinstance(redacted_data, dict):
        redacted_data = {"value": redacted_data}

    provenance = dict(redact_value(response.provenance, mask_pii=True) or {})
    provenance.setdefault("tool_name", tool_name)
    provenance.setdefault("original_event_time", event_time_utc.isoformat())
    provenance.setdefault("original_captured_at", captured_at_utc.isoformat())
    provenance.setdefault("clock_uncertainty_ms", int(provenance.get("clock_uncertainty_ms", 0) or 0))
    provenance["untrusted_content"] = True
    if response.error:
        provenance["error"] = redact_value(response.error, mask_pii=True)
    if _contains_directive_text(redacted_data):
        provenance["untrusted_directive_detected"] = True

    return Evidence(
        id=evidence_id,
        source_ref=response.source_ref or f"tool:{tool_name}",
        component=response.component,
        run=response.run,
        time_window=dict(response.time_window),
        event_time=event_time_utc,
        captured_at=captured_at_utc,
        freshness=response.freshness.lower(),
        availability=response.availability.lower(),
        coverage=response.coverage.lower(),
        redacted_value=redacted_data,
        provenance=provenance,
    )


def _extract_dependency_graph(response: ToolResponse) -> DependencyGraphSnapshot | None:
    """Parse Relay's `get_dependencies()` output without building a new graph."""
    if response.availability.lower() != "available":
        return None
    data = response.data or {}
    if not data:
        return None
    if "nodes" in data or "edges" in data:
        try:
            return DependencyGraphSnapshot.model_validate(data)
        except Exception:  # noqa: BLE001 - malformed graph snapshot stays None (unknown)
            return None
    return None


def collect_api_evidence(
    incident: IncidentContext,
    connector: Any,
    *,
    budget: BudgetContext | None = None,
    tools_to_run: list[str] | None = None,
    id_prefix: str = "E",
) -> CollectedEvidenceBundle:
    """Deterministically collect, normalize, deduplicate, and audit API evidence."""
    bundle = CollectedEvidenceBundle()
    selected = list(tools_to_run) if tools_to_run is not None else list(DEFAULT_COLLECTION_ORDER)
    seen_fingerprints: dict[str, str] = {}
    counter = 0

    for tool_name in selected:
        wrapper = TOOL_REGISTRY.get(tool_name)
        if wrapper is None:
            bundle.warnings.append(f"Skipped unknown or non-allowlisted tool: {tool_name}")
            continue

        if tool_name == "compare_runs":
            response, record = wrapper(
                connector,
                incident.component,
                incident.run,
                incident.baseline_run,
                incident.time_window,
                budget=budget,
            )
        elif tool_name == "get_peer_consumer_health":
            if not incident.peer_consumers:
                # Explicitly surface peer comparison as missing/unavailable rather than inventing peers.
                now = datetime.now(timezone.utc)
                response = ToolResponse(
                    source_ref="tool:get_peer_consumer_health",
                    component=incident.component,
                    run=incident.run,
                    time_window=dict(incident.time_window),
                    event_time=now,
                    captured_at=now,
                    freshness="unknown",
                    availability="missing",
                    coverage="none",
                    data={"reason": "No matched peer consumers provided in incident scope."},
                    provenance={"tool_name": tool_name, "read_only": True},
                )
                record = ToolCallRecord(
                    tool_name=tool_name,
                    redacted_arguments={
                        "component": incident.component,
                        "peer_consumers": [],
                        "time_window": dict(incident.time_window),
                    },
                    status="missing",
                    duration_ms=0.0,
                    retries=0,
                    started_at=now,
                    completed_at=now,
                )
            else:
                response, record = wrapper(
                    connector,
                    incident.component,
                    incident.peer_consumers,
                    incident.time_window,
                    budget=budget,
                    run=incident.run,
                )
        else:
            response, record = wrapper(
                connector,
                incident.component,
                incident.time_window,
                budget=budget,
                run=incident.run,
            )

        fp = _fingerprint(response)
        if fp in seen_fingerprints:
            existing_id = seen_fingerprints[fp]
            record.evidence_ids.append(existing_id)
            bundle.tool_calls.append(record)
            existing_ev = next((e for e in bundle.evidence if e.id == existing_id), None)
            if existing_ev is not None:
                bundle.evidence_by_tool.setdefault(tool_name, []).append(existing_ev)
            continue

        counter += 1
        ev_id = f"{id_prefix}{counter:02d}"
        seen_fingerprints[fp] = ev_id
        evidence = response_to_evidence(response, evidence_id=ev_id, tool_name=tool_name)
        record.evidence_ids.append(ev_id)

        bundle.evidence.append(evidence)
        bundle.tool_calls.append(record)
        bundle.evidence_by_tool.setdefault(tool_name, []).append(evidence)

        if evidence.provenance.get("untrusted_directive_detected"):
            bundle.warnings.append(
                f"Evidence {ev_id} ({tool_name}) contains untrusted directive-like text; treated strictly as data."
            )

        if tool_name == "get_dependencies" and bundle.dependency_graph is None:
            graph = _extract_dependency_graph(response)
            if graph is not None:
                bundle.dependency_graph = graph
            elif is_evidence_usable(evidence):
                bundle.warnings.append(
                    f"Evidence {ev_id} from get_dependencies() did not contain a valid dependency graph snapshot."
                )

        if not is_evidence_usable(evidence):
            reason = unknown_reason(evidence) or "incomplete evidence"
            bundle.missing_evidence.append(
                MissingEvidenceItem(
                    tool_name=tool_name,
                    component=evidence.component,
                    reason=response.error or f"Evidence {ev_id} unavailable for proof checks ({reason}).",
                    availability=evidence.availability,
                    freshness=evidence.freshness,
                    coverage=evidence.coverage,
                )
            )

        if record.status == "budget_exhausted":
            bundle.warnings.append(
                f"Investigation budget exhausted at tool '{tool_name}'; remaining tools skipped."
            )
            break

    # Chronologically sort evidence by normalized UTC event_time (preserving original timestamps in provenance).
    bundle.evidence.sort(key=lambda e: (e.event_time, e.id))
    return bundle
