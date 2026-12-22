"""Tests for HTTP 401/403 authentication and permission failures."""

from __future__ import annotations

from backend.app.failure_modules.api_failure import (
    PredictionState,
    VerificationRequest,
    VerificationStatus,
    analyze_api_failure,
    run_isolated_verification,
)

from conftest import MockConnector, make_incident, make_response


def test_http_401_403_local_credential_expiry(base_dependencies):
    incident = make_incident(
        symptoms=[
            {
                "id": "S01",
                "type": "http_401",
                "description": "Only HTTP 401 and 403 unauthorized responses returned",
                "component": "ingestion-service",
            }
        ]
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_api_metrics": make_response(
                "get_api_metrics",
                {"status_counts": {"401": 320, "403": 40, "200": 0}},
            ),
            "get_api_responses": make_response(
                "get_api_responses",
                {"samples": [{"status_code": 401}, {"status_code": 403}], "credential_expired": True},
            ),
            "get_provider_health": make_response(
                "get_provider_health",
                {"provider_status": "operational", "provider_auth_incident": False},
            ),
            "get_peer_consumer_health": make_response(
                "get_peer_consumer_health",
                {"peers": [{"name": "peer-consumer-a", "status": "healthy"}]},
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    local_auth = next(h for h in findings.hypotheses if h.category == "credential_or_permission")
    local_res = [r for r in findings.prediction_results if r.hypothesis_id == local_auth.id]
    assert all(r.state == PredictionState.SUPPORTS for r in local_res)
    assert any(e.relation == "auth_or_permission_failure" for e in findings.candidate_causal_edges)

    prov_auth = next(h for h in findings.hypotheses if h.category == "provider_auth_issue")
    prov_res = [r for r in findings.prediction_results if r.hypothesis_id == prov_auth.id]
    assert all(r.state == PredictionState.CONTRADICTS for r in prov_res)


def test_http_401_403_provider_side_auth_incident(base_dependencies):
    incident = make_incident(
        symptoms=[
            {
                "id": "S01",
                "type": "http_403",
                "description": "HTTP 403 forbidden errors across consumers",
                "component": "ingestion-service",
            }
        ]
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_api_metrics": make_response(
                "get_api_metrics",
                {"status_counts": {"401": 50, "403": 200}},
            ),
            "get_api_responses": make_response(
                "get_api_responses",
                {"samples": [{"status_code": 403}]},
            ),
            "get_provider_health": make_response(
                "get_provider_health",
                {"provider_status": "degraded", "provider_auth_incident": True},
            ),
            "get_peer_consumer_health": make_response(
                "get_peer_consumer_health",
                {"peers": [{"name": "peer-consumer-a", "status": "failing", "auth_error": True}]},
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    prov_auth = next(h for h in findings.hypotheses if h.category == "provider_auth_issue")
    prov_res = [r for r in findings.prediction_results if r.hypothesis_id == prov_auth.id]
    assert all(r.state == PredictionState.SUPPORTS for r in prov_res)
    assert any(e.relation == "provider_auth_service_issue" for e in findings.candidate_causal_edges)

    local_auth = next(h for h in findings.hypotheses if h.category == "credential_or_permission")
    local_res = [r for r in findings.prediction_results if r.hypothesis_id == local_auth.id]
    assert any(r.state == PredictionState.CONTRADICTS for r in local_res)


def test_auth_verification_adapter_stays_read_only():
    res = run_isolated_verification(
        VerificationRequest(
            hypothesis_id="H1",
            mechanism="Expired credential causing HTTP 401",
            predicted_observation="401 responses",
            target_scope="ingestion-service",
            live_evidence_ids=["E02"],
        )
    )
    assert res.status == VerificationStatus.UNSUPPORTED
    assert res.live_corroboration == "corroborated_by_live_ids"
