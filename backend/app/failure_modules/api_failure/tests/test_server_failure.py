"""Tests for HTTP 500/503 server failures, dependencies, and compound incidents."""

from __future__ import annotations

from backend.app.failure_modules.api_failure import PredictionState, analyze_api_failure

from conftest import MockConnector, make_incident, make_response


def test_http_500_and_503_provider_outage(base_dependencies):
    incident = make_incident(
        symptoms=[
            {
                "id": "S01",
                "type": "http_503",
                "description": "External API returning HTTP 500 and 503 errors",
                "component": "ingestion-service",
            }
        ]
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_api_metrics": make_response(
                "get_api_metrics",
                {"status_counts": {"500": 150, "503": 420, "200": 80}},
                event_offset_min=4,
            ),
            "get_api_responses": make_response(
                "get_api_responses",
                {"samples": [{"status_code": 503}, {"status_code": 500}]},
                event_offset_min=4,
            ),
            "get_provider_health": make_response(
                "get_provider_health",
                {"provider_status": "major_outage"},
                event_offset_min=2,
            ),
            "get_peer_consumer_health": make_response(
                "get_peer_consumer_health",
                {"peers": [{"name": "peer-consumer-a", "status": "failing", "status_counts": {"503": 200}}]},
                event_offset_min=4,
            ),
            "get_recent_changes": make_response(
                "get_recent_changes",
                {"changes": [{"id": "ui-9", "scope": "ui_only", "affects_target_path": False}]},
                event_offset_min=0,
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    prov_hyp = next(h for h in findings.hypotheses if h.category == "provider_outage")
    prov_results = [r for r in findings.prediction_results if r.hypothesis_id == prov_hyp.id]
    assert all(r.state == PredictionState.SUPPORTS for r in prov_results)
    assert any(e.relation == "upstream_provider_degradation" for e in findings.candidate_causal_edges)

    dns_hyp = next(h for h in findings.hypotheses if h.category == "local_network_dns")
    dns_results = [r for r in findings.prediction_results if r.hypothesis_id == dns_hyp.id]
    assert any(r.state == PredictionState.CONTRADICTS for r in dns_results)


def test_compound_incident_keeps_non_api_symptoms_unexplained(base_dependencies):
    """Schema/SQL/transformation faults must NOT be absorbed into API diagnosis."""
    incident = make_incident(
        symptoms=[
            {
                "id": "S01",
                "type": "http_429",
                "description": "Ingestion slows due to HTTP 429 responses",
                "component": "ingestion-service",
            },
            {
                "id": "S02",
                "type": "schema_error",
                "description": "Transformation failed: removed column weight_kg in SQL query",
                "component": "transform-job",
                "domain": "schema",
            },
            {
                "id": "S03",
                "type": "sql_syntax",
                "description": "SQL error on downstream reporting transformation",
                "component": "transform-job",
            },
        ]
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_quota_history": make_response(
                "get_quota_history",
                {"previous_quota": 5000, "current_quota": 1000, "quota_reduced": True},
                event_offset_min=2,
            ),
            "get_api_responses": make_response(
                "get_api_responses",
                {"samples": [{"status_code": 429}]},
                event_offset_min=4,
            ),
            "get_api_metrics": make_response(
                "get_api_metrics",
                {"status_counts": {"429": 500}},
                event_offset_min=4,
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    explained_ids = {s.id for s in findings.explained_symptoms}
    unexplained_ids = {s.id for s in findings.unexplained_symptoms}

    assert "S01" in explained_ids
    assert "S02" in unexplained_ids
    assert "S03" in unexplained_ids
