"""Tests for matched peer-consumer comparison rules."""

from __future__ import annotations

from backend.app.failure_modules.api_failure import PredictionState, analyze_api_failure

from conftest import MockConnector, make_incident, make_response


def test_unchanged_peer_with_429_supports_shared_cause_but_not_quota_reduction(base_dependencies):
    """Spec §4 rule:
    An unchanged peer experiencing HTTP 429 supports a shared upstream cause over
    a local regression, but does NOT by itself prove quota reduction.
    """
    incident = make_incident(
        peer_consumers=["peer-consumer-a", "peer-consumer-b"],
        symptoms=[{"id": "S01", "type": "http_429", "description": "HTTP 429 throttling"}],
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_api_metrics": make_response(
                "get_api_metrics",
                {"status_counts": {"429": 600}, "request_rate": 1000, "baseline_request_rate": 1000},
            ),
            "get_api_responses": make_response(
                "get_api_responses",
                {"samples": [{"status_code": 429}]},
            ),
            "get_peer_consumer_health": make_response(
                "get_peer_consumer_health",
                {
                    "peers": [
                        {"name": "peer-consumer-a", "status": "throttled", "status_counts": {"429": 250}},
                        {"name": "peer-consumer-b", "status": "throttled", "status_counts": {"429": 180}},
                    ]
                },
            ),
            # No quota history!
            "get_quota_history": make_response(
                "get_quota_history",
                {},
                freshness="unknown",
                availability="missing",
                coverage="none",
            ),
            "get_recent_changes": make_response(
                "get_recent_changes",
                {"changes": [{"id": "dep-1", "affects_target_path": True}]},
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    quota_hyp = next(h for h in findings.hypotheses if h.category == "rate_limit_quota")
    peer_res = next(
        r for r in findings.prediction_results
        if r.hypothesis_id == quota_hyp.id and "peer" in r.explanation.lower()
    )
    quota_res = next(
        r for r in findings.prediction_results
        if r.hypothesis_id == quota_hyp.id and "quota history" in r.explanation.lower()
    )
    assert peer_res.state == PredictionState.SUPPORTS
    assert "does not by itself prove quota reduction" in peer_res.explanation.lower()
    assert quota_res.state == PredictionState.UNKNOWN
    assert not any("quota_reduced" in e.relation for e in findings.candidate_causal_edges)

    # Local deployment regression hypothesis is contradicted by shared peer 429.
    deploy_hyp = next(h for h in findings.hypotheses if h.category == "deployment_regression")
    deploy_peer = next(
        r for r in findings.prediction_results
        if r.hypothesis_id == deploy_hyp.id and "peer" in r.explanation.lower()
    )
    assert deploy_peer.state == PredictionState.CONTRADICTS


def test_healthy_peer_weakens_shared_upstream_cause(base_dependencies):
    incident = make_incident(
        peer_consumers=["peer-consumer-a"],
        symptoms=[{"id": "S01", "type": "http_429", "description": "HTTP 429 throttling"}],
    )
    connector = MockConnector(
        {
            "get_dependencies": base_dependencies,
            "get_api_metrics": make_response(
                "get_api_metrics",
                {"status_counts": {"429": 400}, "request_rate": 3000, "baseline_request_rate": 1000},
            ),
            "get_api_responses": make_response(
                "get_api_responses",
                {"samples": [{"status_code": 429}]},
            ),
            "get_peer_consumer_health": make_response(
                "get_peer_consumer_health",
                {"peers": [{"name": "peer-consumer-a", "status": "healthy"}]},
            ),
        }
    )

    findings = analyze_api_failure(incident, connector)

    quota_hyp = next(h for h in findings.hypotheses if h.category == "rate_limit_quota")
    quota_peer = next(
        r for r in findings.prediction_results
        if r.hypothesis_id == quota_hyp.id and "peer" in r.explanation.lower()
    )
    traffic_hyp = next(h for h in findings.hypotheses if h.category == "rate_limit_traffic")
    traffic_peer = next(
        r for r in findings.prediction_results
        if r.hypothesis_id == traffic_hyp.id and "peer" in r.explanation.lower()
    )
    assert quota_peer.state == PredictionState.CONTRADICTS
    assert traffic_peer.state == PredictionState.SUPPORTS


def test_missing_peer_consumers_remains_unknown(base_dependencies):
    incident = make_incident(
        peer_consumers=[],
        symptoms=[{"id": "S01", "type": "http_503", "description": "HTTP 503 service unavailable"}],
    )
    connector = MockConnector({"get_dependencies": base_dependencies})

    findings = analyze_api_failure(incident, connector)

    assert any(m.tool_name == "get_peer_consumer_health" for m in findings.missing_evidence)
    prov_hyp = next(h for h in findings.hypotheses if h.category == "provider_outage")
    peer_res = next(
        r for r in findings.prediction_results
        if r.hypothesis_id == prov_hyp.id and "peer" in r.explanation.lower()
    )
    assert peer_res.state == PredictionState.UNKNOWN
