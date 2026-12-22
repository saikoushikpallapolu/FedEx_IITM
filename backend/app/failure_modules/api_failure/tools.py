"""Read-only typed tool wrappers exposed to Relay's shared tool registry.

Design constraints:
- All investigated systems remain strictly read-only.
- Accepts injected connector and optional shared `BudgetContext`.
- Does NOT implement a global budget manager or recreate NetworkX graphs.
- Redacts arguments and payloads, preserves provenance/coverage/freshness/availability.
- Never turns denied/missing/unsupported/failed reads into healthy observations.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from .contracts_stub import BudgetContext, ToolResponse, ensure_utc
from .playbook import ALL_TOOL_DESCRIPTORS
from .redaction import redact_string, redact_tool_arguments, redact_value
from .schemas import ToolCallRecord, ToolDescriptor


class ReadOnlyPolicyError(PermissionError):
    """Raised when an operation attempts a disallowed or mutating action."""


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _check_budget(
    budget: BudgetContext | None,
    *,
    tool_name: str,
    redacted_args: dict[str, Any],
) -> tuple[ToolResponse, ToolCallRecord] | None:
    """Return an explicit budget-exhausted response if the shared budget denies a call."""
    if budget is None:
        return None

    now = _now_utc()
    if not budget.can_call(1):
        reason = (
            "Shared deadline exceeded"
            if budget.remaining_seconds() <= 0
            else "Shared tool call budget exhausted"
        )
        resp = ToolResponse(
            source_ref=f"tool:{tool_name}",
            component=str(redacted_args.get("component", "unknown")),
            run=redacted_args.get("current_run") or redacted_args.get("run"),
            time_window=dict(redacted_args.get("time_window", {})),
            event_time=now,
            captured_at=now,
            freshness="unknown",
            availability="missing",
            coverage="none",
            data={"reason": reason},
            provenance={"tool_name": tool_name, "budget_blocked": True, "read_only": True},
            error=reason,
        )
        rec = ToolCallRecord(
            tool_name=tool_name,
            redacted_arguments=redacted_args,
            status="budget_exhausted",
            duration_ms=0.0,
            retries=0,
            error=reason,
            started_at=now,
            completed_at=now,
        )
        return resp, rec
    return None


def _execute_readonly_tool(
    connector: Any,
    tool_name: str,
    *,
    component: str,
    time_window: dict[str, Any],
    call_args: dict[str, Any],
    budget: BudgetContext | None = None,
    run: str | None = None,
) -> tuple[ToolResponse, ToolCallRecord]:
    """Safely invoke one allowlisted read-only connector method."""
    if tool_name not in ALL_TOOL_DESCRIPTORS:
        raise ReadOnlyPolicyError(f"Tool '{tool_name}' is not in the read-only API allowlist.")

    redacted_args = redact_tool_arguments(
        {"component": component, "time_window": time_window, **call_args}
    )

    blocked = _check_budget(budget, tool_name=tool_name, redacted_args=redacted_args)
    if blocked is not None:
        return blocked

    started_at = _now_utc()
    start_perf = time.perf_counter()

    method = getattr(connector, tool_name, None)
    if method is None or not callable(method):
        completed_at = _now_utc()
        reason = f"Connector does not support read-only tool '{tool_name}'."
        resp = ToolResponse(
            source_ref=f"tool:{tool_name}",
            component=component,
            run=run,
            time_window=dict(time_window),
            event_time=completed_at,
            captured_at=completed_at,
            freshness="unknown",
            availability="unsupported",
            coverage="none",
            data={},
            provenance={"tool_name": tool_name, "read_only": True, "reason": reason},
            error=reason,
        )
        rec = ToolCallRecord(
            tool_name=tool_name,
            redacted_arguments=redacted_args,
            status="unsupported",
            duration_ms=round((time.perf_counter() - start_perf) * 1000.0, 2),
            retries=0,
            error=reason,
            started_at=started_at,
            completed_at=completed_at,
        )
        return resp, rec

    try:
        raw_resp = method(**call_args)
        duration_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)
        completed_at = _now_utc()

        if isinstance(raw_resp, ToolResponse):
            response = raw_resp
        elif isinstance(raw_resp, dict):
            response = ToolResponse.model_validate(raw_resp)
        else:
            raise TypeError(
                f"Tool '{tool_name}' returned unsupported type {type(raw_resp).__name__}."
            )

        # Ensure metadata consistency and redact payload/error/provenance.
        original_event_time = response.provenance.get("original_event_time") or response.event_time.isoformat()
        sanitized_data = redact_value(response.data, mask_pii=True)
        sanitized_prov = redact_value(
            {
                **response.provenance,
                "tool_name": tool_name,
                "read_only": True,
                "original_event_time": original_event_time,
                "captured_at_utc": ensure_utc(response.captured_at).isoformat(),
            },
            mask_pii=True,
        )
        sanitized_error = redact_string(response.error, mask_pii=True) if response.error else None
        effective_duration = response.duration_ms if response.duration_ms > 0 else duration_ms

        response = response.model_copy(
            update={
                "source_ref": response.source_ref or f"tool:{tool_name}",
                "component": response.component or component,
                "run": response.run if response.run is not None else run,
                "time_window": response.time_window or dict(time_window),
                "event_time": ensure_utc(response.event_time),
                "captured_at": ensure_utc(response.captured_at),
                "data": sanitized_data if isinstance(sanitized_data, dict) else {"value": sanitized_data},
                "provenance": sanitized_prov if isinstance(sanitized_prov, dict) else {},
                "error": sanitized_error,
                "duration_ms": effective_duration,
            }
        )

        # Charge shared budget including retries (failures and retries count!).
        calls_consumed = 1 + max(0, int(response.retries))
        if budget is not None:
            budget.consume(count=calls_consumed, duration_ms=effective_duration)

        availability = response.availability.lower()
        if availability == "available" and response.freshness.lower() == "fresh" and response.coverage.lower() == "complete":
            status = "ok"
        elif availability == "available" and response.coverage.lower() == "partial":
            status = "partial"
        elif availability in {"denied", "missing", "unsupported", "timeout", "partial"}:
            status = availability
        else:
            status = "error" if availability == "error" else "partial"

        record = ToolCallRecord(
            tool_name=tool_name,
            redacted_arguments=redacted_args,
            status=status,
            duration_ms=effective_duration,
            retries=max(0, int(response.retries)),
            error=sanitized_error,
            started_at=started_at,
            completed_at=completed_at,
        )
        return response, record

    except PermissionError as exc:
        duration_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)
        completed_at = _now_utc()
        if budget is not None:
            budget.consume(count=1, duration_ms=duration_ms)
        err = redact_string(str(exc) or "Access denied", mask_pii=True)
        resp = ToolResponse(
            source_ref=f"tool:{tool_name}",
            component=component,
            run=run,
            time_window=dict(time_window),
            event_time=completed_at,
            captured_at=completed_at,
            freshness="unknown",
            availability="denied",
            coverage="none",
            data={},
            provenance={"tool_name": tool_name, "read_only": True, "denied": True},
            error=err,
            duration_ms=duration_ms,
        )
        rec = ToolCallRecord(
            tool_name=tool_name,
            redacted_arguments=redacted_args,
            status="denied",
            duration_ms=duration_ms,
            retries=0,
            error=err,
            started_at=started_at,
            completed_at=completed_at,
        )
        return resp, rec

    except TimeoutError as exc:
        duration_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)
        completed_at = _now_utc()
        if budget is not None:
            budget.consume(count=1, duration_ms=duration_ms)
        err = redact_string(str(exc) or "Tool call timed out", mask_pii=True)
        resp = ToolResponse(
            source_ref=f"tool:{tool_name}",
            component=component,
            run=run,
            time_window=dict(time_window),
            event_time=completed_at,
            captured_at=completed_at,
            freshness="unknown",
            availability="timeout",
            coverage="none",
            data={},
            provenance={"tool_name": tool_name, "read_only": True},
            error=err,
            duration_ms=duration_ms,
        )
        rec = ToolCallRecord(
            tool_name=tool_name,
            redacted_arguments=redacted_args,
            status="timeout",
            duration_ms=duration_ms,
            retries=0,
            error=err,
            started_at=started_at,
            completed_at=completed_at,
        )
        return resp, rec

    except Exception as exc:  # noqa: BLE001 - capture connector failures safely as UNKNOWN evidence
        duration_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)
        completed_at = _now_utc()
        if budget is not None:
            budget.consume(count=1, duration_ms=duration_ms)
        err = redact_string(f"{type(exc).__name__}: {exc}", mask_pii=True)
        resp = ToolResponse(
            source_ref=f"tool:{tool_name}",
            component=component,
            run=run,
            time_window=dict(time_window),
            event_time=completed_at,
            captured_at=completed_at,
            freshness="unknown",
            availability="error",
            coverage="none",
            data={},
            provenance={"tool_name": tool_name, "read_only": True},
            error=err,
            duration_ms=duration_ms,
        )
        rec = ToolCallRecord(
            tool_name=tool_name,
            redacted_arguments=redacted_args,
            status="error",
            duration_ms=duration_ms,
            retries=0,
            error=err,
            started_at=started_at,
            completed_at=completed_at,
        )
        return resp, rec


# ---------------------------------------------------------------------------
# Shared Relay read-only tool wrappers
# ---------------------------------------------------------------------------


def get_metrics(
    connector: Any,
    component: str,
    time_window: dict[str, Any],
    *,
    budget: BudgetContext | None = None,
    run: str | None = None,
    **kwargs: Any,
) -> tuple[ToolResponse, ToolCallRecord]:
    return _execute_readonly_tool(
        connector,
        "get_metrics",
        component=component,
        time_window=time_window,
        call_args={"component": component, "time_window": time_window, **kwargs},
        budget=budget,
        run=run,
    )


def get_recent_errors(
    connector: Any,
    component: str,
    time_window: dict[str, Any],
    *,
    budget: BudgetContext | None = None,
    run: str | None = None,
    **kwargs: Any,
) -> tuple[ToolResponse, ToolCallRecord]:
    return _execute_readonly_tool(
        connector,
        "get_recent_errors",
        component=component,
        time_window=time_window,
        call_args={"component": component, "time_window": time_window, **kwargs},
        budget=budget,
        run=run,
    )


def get_recent_changes(
    connector: Any,
    component: str,
    time_window: dict[str, Any],
    *,
    budget: BudgetContext | None = None,
    run: str | None = None,
    **kwargs: Any,
) -> tuple[ToolResponse, ToolCallRecord]:
    return _execute_readonly_tool(
        connector,
        "get_recent_changes",
        component=component,
        time_window=time_window,
        call_args={"component": component, "time_window": time_window, **kwargs},
        budget=budget,
        run=run,
    )


def get_dependencies(
    connector: Any,
    component: str,
    time_window: dict[str, Any],
    *,
    budget: BudgetContext | None = None,
    run: str | None = None,
    **kwargs: Any,
) -> tuple[ToolResponse, ToolCallRecord]:
    """Consume Relay's shared dependency snapshot without creating a new graph."""
    return _execute_readonly_tool(
        connector,
        "get_dependencies",
        component=component,
        time_window=time_window,
        call_args={"component": component, "time_window": time_window, **kwargs},
        budget=budget,
        run=run,
    )


def compare_runs(
    connector: Any,
    component: str,
    current_run: str | None,
    baseline_run: str | None,
    time_window: dict[str, Any],
    *,
    budget: BudgetContext | None = None,
    **kwargs: Any,
) -> tuple[ToolResponse, ToolCallRecord]:
    return _execute_readonly_tool(
        connector,
        "compare_runs",
        component=component,
        time_window=time_window,
        call_args={
            "component": component,
            "current_run": current_run,
            "baseline_run": baseline_run,
            "time_window": time_window,
            **kwargs,
        },
        budget=budget,
        run=current_run,
    )


# ---------------------------------------------------------------------------
# API-specific read-only tool wrappers
# ---------------------------------------------------------------------------


def get_api_metrics(
    connector: Any,
    component: str,
    time_window: dict[str, Any],
    *,
    budget: BudgetContext | None = None,
    run: str | None = None,
    **kwargs: Any,
) -> tuple[ToolResponse, ToolCallRecord]:
    return _execute_readonly_tool(
        connector,
        "get_api_metrics",
        component=component,
        time_window=time_window,
        call_args={"component": component, "time_window": time_window, **kwargs},
        budget=budget,
        run=run,
    )


def get_api_responses(
    connector: Any,
    component: str,
    time_window: dict[str, Any],
    *,
    budget: BudgetContext | None = None,
    run: str | None = None,
    **kwargs: Any,
) -> tuple[ToolResponse, ToolCallRecord]:
    return _execute_readonly_tool(
        connector,
        "get_api_responses",
        component=component,
        time_window=time_window,
        call_args={"component": component, "time_window": time_window, **kwargs},
        budget=budget,
        run=run,
    )


def get_retry_history(
    connector: Any,
    component: str,
    time_window: dict[str, Any],
    *,
    budget: BudgetContext | None = None,
    run: str | None = None,
    **kwargs: Any,
) -> tuple[ToolResponse, ToolCallRecord]:
    return _execute_readonly_tool(
        connector,
        "get_retry_history",
        component=component,
        time_window=time_window,
        call_args={"component": component, "time_window": time_window, **kwargs},
        budget=budget,
        run=run,
    )


def get_quota_history(
    connector: Any,
    component: str,
    time_window: dict[str, Any],
    *,
    budget: BudgetContext | None = None,
    run: str | None = None,
    **kwargs: Any,
) -> tuple[ToolResponse, ToolCallRecord]:
    return _execute_readonly_tool(
        connector,
        "get_quota_history",
        component=component,
        time_window=time_window,
        call_args={"component": component, "time_window": time_window, **kwargs},
        budget=budget,
        run=run,
    )


def get_peer_consumer_health(
    connector: Any,
    component: str,
    peer_consumers: list[str],
    time_window: dict[str, Any],
    *,
    budget: BudgetContext | None = None,
    run: str | None = None,
    **kwargs: Any,
) -> tuple[ToolResponse, ToolCallRecord]:
    return _execute_readonly_tool(
        connector,
        "get_peer_consumer_health",
        component=component,
        time_window=time_window,
        call_args={
            "component": component,
            "peer_consumers": list(peer_consumers),
            "time_window": time_window,
            **kwargs,
        },
        budget=budget,
        run=run,
    )


def get_provider_health(
    connector: Any,
    component: str,
    time_window: dict[str, Any],
    *,
    budget: BudgetContext | None = None,
    run: str | None = None,
    **kwargs: Any,
) -> tuple[ToolResponse, ToolCallRecord]:
    return _execute_readonly_tool(
        connector,
        "get_provider_health",
        component=component,
        time_window=time_window,
        call_args={"component": component, "time_window": time_window, **kwargs},
        budget=budget,
        run=run,
    )


TOOL_REGISTRY: dict[str, Callable[..., tuple[ToolResponse, ToolCallRecord]]] = {
    "get_metrics": get_metrics,
    "get_recent_errors": get_recent_errors,
    "get_recent_changes": get_recent_changes,
    "get_dependencies": get_dependencies,
    "compare_runs": compare_runs,
    "get_api_metrics": get_api_metrics,
    "get_api_responses": get_api_responses,
    "get_retry_history": get_retry_history,
    "get_quota_history": get_quota_history,
    "get_peer_consumer_health": get_peer_consumer_health,
    "get_provider_health": get_provider_health,
}


def get_tool_descriptors() -> dict[str, ToolDescriptor]:
    """Return read-only metadata for all tools exposed to Relay's shared registry."""
    return dict(ALL_TOOL_DESCRIPTORS)
