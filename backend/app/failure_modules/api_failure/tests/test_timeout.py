"""Tests for request timeouts, high latency without errors, DNS/network vs provider outage,
and overlapping clock-uncertainty ordering.
"""

from __future__ import annotations

from backend.app.failure_modules.api_failure import (
    PredictionState,
    analyze_api_failure,
    compare_event_order,
    is_evidence_usable,
)
from backend.app.failure_modules.api_failure.evidence_collector import response_to_evidence

from conftest import MockConnector, make_incident, make_response


def test_request_timeouts_with_provider_stall(base_dependencies):
    incident = make_incident(
        symptoms=[
            {
                "id": "S01",
                "type": "timeout",
                "description": "Upstream API request timeouts spiking",
                "component": "ingestion-service",
            }
        ]
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_api_metrics": make_response(
                "get_api_metrics",
                {"timeout_rate": 0.42, "timeouts": 210, "status_counts": {"504": 120}},
            ),
            "get_api_responses": make_response(
                "get_api_responses",
                {"error_type": "read_timeout", "samples": [{"status_code": 504}]},
            ),
            "get_provider_health": make_response(
                "get_provider_health",
                {"provider_status": "degraded"},
            ),
            "get_peer_consumer_health": make_response(
                "get_peer_consumer_health",
                {"peers": [{"name": "peer-consumer-a", "status": "degraded", "timeout_rate": 0.38}]},
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    timeout_hyp = next(h for h in findings.hypotheses if h.category == "timeout_saturation")
    assert any(
        r.state == PredictionState.SUPPORTS
        for r in findings.prediction_results
        if r.hypothesis_id == timeout_hyp.id
    )
    prov_hyp = next(h for h in findings.hypotheses if h.category == "provider_outage")
    assert all(
        r.state == PredictionState.SUPPORTS
        for r in findings.prediction_results
        if r.hypothesis_id == prov_hyp.id
    )


def test_high_latency_without_http_errors(base_dependencies):
    incident = make_incident(
        symptoms=[
            {
                "id": "S01",
                "type": "high_latency",
                "description": "Abnormally high p95 latency on API calls",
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
                    "status_counts": {"200": 4000, "429": 0, "500": 0, "503": 0},
                    "latency_p95_ms": 2400,
                    "baseline_latency_p95_ms": 180,
                },
            ),
            "get_metrics": make_response(
                "get_metrics",
                {"latency_p95_ms": 2400, "baseline_latency_p95_ms": 180},
            ),
            "get_peer_consumer_health": make_response(
                "get_peer_consumer_health",
                {"peers": [{"name": "peer-consumer-a", "status": "degraded", "high_latency": True}]},
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    lat_hyp = next(h for h in findings.hypotheses if h.category == "high_latency")
    lat_res = [r for r in findings.prediction_results if r.hypothesis_id == lat_hyp.id]
    assert all(r.state == PredictionState.SUPPORTS for r in lat_res)
    assert any(e.relation == "elevated_upstream_latency" for e in findings.candidate_causal_edges)


def test_local_dns_failure_vs_provider_outage(base_dependencies):
    incident = make_incident(
        symptoms=[
            {
                "id": "S01",
                "type": "dns_failure",
                "description": "DNS NXDOMAIN errors when reaching upstream endpoint",
                "component": "ingestion-service",
            }
        ]
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_api_responses": make_response(
                "get_api_responses",
                {"dns_error": True, "error_type": "NXDOMAIN"},
            ),
            "get_recent_errors": make_response(
                "get_recent_errors",
                {"errors": ["gaierror: Name or service not known"]},
            ),
            "get_provider_health": make_response(
                "get_provider_health",
                {"provider_status": "operational"},
            ),
            "get_peer_consumer_health": make_response(
                "get_peer_consumer_health",
                {"peers": [{"name": "peer-consumer-a", "status": "healthy"}]},
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    dns_hyp = next(h for h in findings.hypotheses if h.category == "local_network_dns")
    dns_res = [r for r in findings.prediction_results if r.hypothesis_id == dns_hyp.id]
    assert all(r.state == PredictionState.SUPPORTS for r in dns_res)
    assert any(e.relation == "local_network_or_dns_failure" for e in findings.candidate_causal_edges)

    prov_hyp = next(h for h in findings.hypotheses if h.category == "provider_outage")
    prov_res = [r for r in findings.prediction_results if r.hypothesis_id == prov_hyp.id]
    assert any(r.state == PredictionState.CONTRADICTS for r in prov_res)


def test_overlapping_clock_uncertainty_is_unordered():
    ev_a = response_to_evidence(
        make_response("get_recent_changes", {"x": 1}, event_offset_min=2, clock_uncertainty_ms=120_000),
        evidence_id="E01",
        tool_name="get_recent_changes",
    )
    ev_b = response_to_evidence(
        make_response("get_api_responses", {"y": 2}, event_offset_min=3, clock_uncertainty_ms=120_000),
        evidence_id="E02",
        tool_name="get_api_responses",
    )
    assert is_evidence_usable(ev_a)
    assert compare_event_order(ev_a, ev_b) == "unordered_overlap"
