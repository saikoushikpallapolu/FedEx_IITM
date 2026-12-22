"""Tests for UNKNOWN evidence handling: denied logs, missing/stale evidence,
budget exhaustion, connector failures, and deduplication.
"""

from __future__ import annotations

from backend.app.failure_modules.api_failure import (
    PredictionState,
    analyze_api_failure,
    collect_api_evidence,
)

from conftest import FakeBudget, MockConnector, make_incident, make_response


def test_denied_logs_result_in_unknown_never_healthy(base_dependencies):
    incident = make_incident(
        symptoms=[{"id": "S01", "type": "dns", "description": "DNS or connectivity issue"}]
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_api_responses": PermissionError("IAM denied: cannot read API response logs"),
            "get_recent_errors": make_response(
                "get_recent_errors",
                {},
                freshness="unknown",
                availability="denied",
                coverage="none",
                error="403 log reader access denied",
            ),
            "get_provider_health": make_response(
                "get_provider_health",
                {"provider_status": "operational"},
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    dns_hyp = next(h for h in findings.hypotheses if h.category == "local_network_dns")
    dns_p1 = next(
        r for r in findings.prediction_results
        if r.hypothesis_id == dns_hyp.id and "dns" in r.explanation.lower()
    )
    # Denied logs MUST be UNKNOWN — never CONTRADICTS ("healthy")!
    assert dns_p1.state == PredictionState.UNKNOWN
    assert dns_hyp.id in findings.unresolved_alternatives
    assert any(m.availability == "denied" for m in findings.missing_evidence)
    assert any(tc.status == "denied" for tc in findings.tool_calls)


def test_stale_and_missing_evidence_stays_unknown(base_dependencies):
    incident = make_incident(
        symptoms=[{"id": "S01", "type": "http_429", "description": "HTTP 429 rate limiting"}]
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_quota_history": make_response(
                "get_quota_history",
                {"previous_quota": 1000, "current_quota": 1000, "quota_reduced": False},
                freshness="stale",
                availability="available",
                coverage="complete",
            ),
            "get_api_responses": make_response(
                "get_api_responses",
                {"samples": [{"status_code": 429}]},
            ),
            "get_api_metrics": make_response(
                "get_api_metrics",
                {"status_counts": {"429": 250}},
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    quota_hyp = next(h for h in findings.hypotheses if h.category == "rate_limit_quota")
    quota_res = next(
        r for r in findings.prediction_results
        if r.hypothesis_id == quota_hyp.id and "quota history" in r.explanation.lower()
    )
    # Even though stale payload says quota_reduced=False, it MUST be UNKNOWN and NOT contradict!
    assert quota_res.state == PredictionState.UNKNOWN
    assert quota_res.is_contradiction is False
    assert quota_hyp.id in findings.unresolved_alternatives


def test_budget_exhaustion_and_tool_failures():
    budget = FakeBudget(max_tool_calls=2, remaining_secs=60.0)
    incident = make_incident(
        symptoms=[{"id": "S01", "type": "http_503", "description": "HTTP 503 outage"}]
    )
    connector = MockConnector(
        {
            "get_dependencies": TimeoutError("graph service timed out"),
            "get_api_metrics": RuntimeError("metrics backend 500"),
        }
    )

    findings = analyze_api_failure(incident, connector, budget=budget)

    statuses = [tc.status for tc in findings.tool_calls]
    assert "timeout" in statuses
    assert "error" in statuses
    assert "budget_exhausted" in statuses
    assert budget.used_calls == 2
    assert any("budget exhausted" in w.lower() for w in findings.warnings)


def test_deduplication_by_source_event_id():
    incident = make_incident(symptoms=[{"id": "S01", "type": "http_429", "description": "429"}])
    dup_resp = make_response(
        "get_api_metrics",
        {"status_counts": {"429": 100}},
        source_event_id="evt-dup-1",
    )
    connector = MockConnector(
        {
            "get_api_metrics": dup_resp,
            "get_api_responses": dup_resp,
        }
    )
    bundle = collect_api_evidence(
        incident,
        connector,
        tools_to_run=["get_api_metrics", "get_api_responses"],
    )
    assert len(bundle.evidence) == 1
    assert len(bundle.tool_calls) == 2
    assert bundle.tool_calls[0].evidence_ids == bundle.tool_calls[1].evidence_ids
