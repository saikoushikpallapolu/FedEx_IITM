"""Tests for normal API responses, HTTP 429 quota reduction, withdrawn quota history,
request-rate spikes, retry amplification, and isolated quota/retry verification.
"""

from __future__ import annotations

from backend.app.failure_modules.api_failure import (
    PredictionState,
    VerificationRequest,
    VerificationStatus,
    analyze_api_failure,
    run_isolated_verification,
)

from conftest import MockConnector, make_incident, make_response


def test_normal_api_responses_no_failure_causal_edges(base_dependencies):
    incident = make_incident(
        symptoms=[
            {
                "id": "S01",
                "type": "api_check",
                "description": "Routine API health verification",
                "component": "ingestion-service",
            }
        ]
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_api_metrics": make_response(
                "get_api_metrics",
                {
                    "status_counts": {"200": 5000, "429": 0, "500": 0, "503": 0},
                    "request_rate": 100,
                    "baseline_request_rate": 98,
                    "latency_p95_ms": 120,
                    "baseline_latency_p95_ms": 115,
                    "timeout_rate": 0.0,
                },
            ),
            "get_api_responses": make_response(
                "get_api_responses",
                {"samples": [{"status_code": 200}]},
            ),
            "get_quota_history": make_response(
                "get_quota_history",
                {"previous_quota": 1000, "current_quota": 1000, "quota_reduced": False},
            ),
            "get_retry_history": make_response(
                "get_retry_history",
                {"retry_amplification_ratio": 1.0, "retry_storm": False},
            ),
            "get_provider_health": make_response(
                "get_provider_health",
                {"provider_status": "healthy"},
            ),
            "get_peer_consumer_health": make_response(
                "get_peer_consumer_health",
                {"peers": [{"name": "peer-consumer-a", "status": "healthy"}]},
            ),
            "get_recent_changes": make_response(
                "get_recent_changes",
                {"changes": [{"id": "chg-1", "scope": "ui_only", "affects_target_path": False}]},
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    assert findings.failure_domain == "API_FAILURE"
    assert 3 <= len(findings.hypotheses) <= 5
    assert any(h.is_open_alternative for h in findings.hypotheses)
    assert findings.candidate_causal_edges == []
    assert findings.metadata["writes_executed"] == 0


def test_http_429_with_confirmed_quota_history(base_dependencies):
    incident = make_incident(
        symptoms=[
            {
                "id": "S01",
                "type": "http_429",
                "description": "Ingestion receiving HTTP 429 throttling responses",
                "component": "ingestion-service",
            }
        ]
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_quota_history": make_response(
                "get_quota_history",
                {"previous_quota": 10000, "current_quota": 2000, "quota_reduced": True},
                event_offset_min=2,
            ),
            "get_api_responses": make_response(
                "get_api_responses",
                {"samples": [{"status_code": 429, "retry_after_seconds": 30}]},
                event_offset_min=4,
            ),
            "get_api_metrics": make_response(
                "get_api_metrics",
                {
                    "status_counts": {"200": 2000, "429": 1200},
                    "request_rate": 10000,
                    "baseline_request_rate": 10000,
                },
                event_offset_min=4,
            ),
            "get_retry_history": make_response(
                "get_retry_history",
                {"retry_amplification_ratio": 1.05, "retry_storm": False},
                event_offset_min=4,
            ),
            "get_peer_consumer_health": make_response(
                "get_peer_consumer_health",
                {"peers": [{"name": "peer-consumer-a", "status": "throttled", "status_counts": {"429": 400}}]},
                event_offset_min=4,
            ),
            "get_recent_changes": make_response(
                "get_recent_changes",
                {"changes": [{"id": "ui-42", "scope": "dashboard_styling", "affects_target_path": False}]},
                event_offset_min=0,
            ),
        }
    )

    findings = analyze_api_failure(
        incident,
        connector,
        run_verification=True,
        verification_artifacts={"requests_per_min": 10000, "quota_per_min": 2000, "max_retries": 2},
    )

    quota_hyp = next(h for h in findings.hypotheses if h.category == "rate_limit_quota")
    quota_preds = [r for r in findings.prediction_results if r.hypothesis_id == quota_hyp.id]
    assert all(r.state == PredictionState.SUPPORTS for r in quota_preds)

    quota_edges = [e for e in findings.candidate_causal_edges if e.relation == "quota_reduced_caused_http_429"]
    assert len(quota_edges) == 1
    assert quota_edges[0].corroborated is True
    assert quota_edges[0].dependency_status == "confirmed"
    assert quota_edges[0].temporal_order == "confirmed_precedes"

    # Coincidental UI-only deployment must be contradicted, not treated as causal.
    deploy_hyp = next(h for h in findings.hypotheses if h.category == "deployment_regression")
    deploy_change_res = next(
        r for r in findings.prediction_results
        if r.hypothesis_id == deploy_hyp.id and "relevant" in r.explanation.lower() or "unrelated" in r.explanation.lower()
    )
    assert deploy_change_res.state == PredictionState.CONTRADICTS

    # Isolated replay performed and explicitly marked as synthetic_local_only.
    performed = [v for v in findings.verification_results if v.status == VerificationStatus.PERFORMED]
    assert performed
    assert performed[0].reproduced_mechanism is True
    assert performed[0].coverage == "synthetic_local_only"


def test_http_429_with_quota_history_withdrawn_retains_429_but_no_quota_claim(base_dependencies):
    """Critical acceptance check: removing quota history MUST keep 429 evidence
    while withdrawing any quota-reduction causal edge/claim.
    """
    incident = make_incident(
        symptoms=[
            {
                "id": "S01",
                "type": "http_429",
                "description": "API returns HTTP 429 throttling",
                "component": "ingestion-service",
            }
        ]
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            # Quota history withdrawn / unavailable!
            "get_quota_history": make_response(
                "get_quota_history",
                {},
                freshness="unknown",
                availability="missing",
                coverage="none",
            ),
            "get_api_responses": make_response(
                "get_api_responses",
                {"samples": [{"status_code": 429}]},
            ),
            "get_api_metrics": make_response(
                "get_api_metrics",
                {
                    "status_counts": {"429": 800, "200": 2000},
                    "request_rate": 10000,
                    "baseline_request_rate": 10000,
                },
            ),
            "get_retry_history": make_response(
                "get_retry_history",
                {"retry_amplification_ratio": 1.0, "retry_storm": False},
            ),
            "get_peer_consumer_health": make_response(
                "get_peer_consumer_health",
                {"peers": [{"name": "peer-consumer-a", "status": "throttled", "status_counts": {"429": 300}}]},
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    # HTTP 429 MUST remain observed evidence.
    assert any(e.redacted_value.get("status_counts", {}).get("429") == 800 for e in findings.evidence)

    quota_hyp = next(h for h in findings.hypotheses if h.category == "rate_limit_quota")
    p_429 = next(
        r for r in findings.prediction_results
        if r.hypothesis_id == quota_hyp.id and "429" in r.explanation
    )
    p_quota = next(
        r for r in findings.prediction_results
        if r.hypothesis_id == quota_hyp.id and "quota history" in r.explanation.lower()
    )
    assert p_429.state == PredictionState.SUPPORTS
    assert p_quota.state == PredictionState.UNKNOWN

    # NO quota-reduction causal edge may be emitted!
    assert not any("quota_reduced" in e.relation for e in findings.candidate_causal_edges)
    assert any("no quota-reduction claim" in w.lower() for w in findings.warnings)
    assert any(m.tool_name == "get_quota_history" for m in findings.missing_evidence)


def test_request_rate_increase_and_retry_amplification(base_dependencies):
    incident = make_incident(
        symptoms=[
            {
                "id": "S01",
                "type": "retry_storm",
                "description": "Excessive retries and HTTP 429 spikes detected",
                "component": "ingestion-service",
            }
        ]
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_api_metrics": make_response(
                "get_api_metrics",
                {
                    "status_counts": {"429": 900, "200": 3000},
                    "request_rate": 4500,
                    "baseline_request_rate": 1500,
                },
                event_offset_min=4,
            ),
            "get_api_responses": make_response(
                "get_api_responses",
                {"samples": [{"status_code": 429}]},
                event_offset_min=4,
            ),
            "get_quota_history": make_response(
                "get_quota_history",
                {"previous_quota": 3000, "current_quota": 3000, "quota_reduced": False},
                event_offset_min=1,
            ),
            "get_retry_history": make_response(
                "get_retry_history",
                {
                    "retry_amplification_ratio": 3.0,
                    "retries_per_request": 2.4,
                    "backoff_misconfigured": True,
                    "retry_storm": True,
                },
                event_offset_min=2,
            ),
            "get_peer_consumer_health": make_response(
                "get_peer_consumer_health",
                {"peers": [{"name": "peer-consumer-a", "status": "healthy"}]},
                event_offset_min=4,
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    quota_hyp = next(h for h in findings.hypotheses if h.category == "rate_limit_quota")
    quota_res = [r for r in findings.prediction_results if r.hypothesis_id == quota_hyp.id]
    assert any(r.state == PredictionState.CONTRADICTS for r in quota_res)

    retry_hyp = next(h for h in findings.hypotheses if h.category == "retry_amplification")
    retry_res = [r for r in findings.prediction_results if r.hypothesis_id == retry_hyp.id]
    assert all(r.state == PredictionState.SUPPORTS for r in retry_res)
    assert any(e.relation == "retry_amplification_increased_outbound_load" for e in findings.candidate_causal_edges)
    assert any(e.relation == "request_rate_spike_exceeded_quota" for e in findings.candidate_causal_edges)


def test_verification_adapter_policy_statuses():
    unsafe = run_isolated_verification(
        VerificationRequest(
            hypothesis_id="H1",
            mechanism="restart the service to verify recovery",
            predicted_observation="errors clear",
            target_scope="ingestion-service",
        )
    )
    assert unsafe.status == VerificationStatus.UNSAFE

    unavailable = run_isolated_verification(
        VerificationRequest(
            hypothesis_id="H2",
            mechanism="throttling under burst traffic",
            predicted_observation="429 spike",
            target_scope="ingestion-service",
            available_artifacts={},
        )
    )
    assert unavailable.status == VerificationStatus.UNAVAILABLE
