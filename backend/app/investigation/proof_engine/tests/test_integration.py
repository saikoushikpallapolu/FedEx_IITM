from backend.app.investigation.proof_engine.engine import run_proof_engine


def test_end_to_end_mock_flow():
    incident = {
        "incident_id": "I-MOCK",
        "failure_domain": "API_RATE_LIMIT",
        "component": "ingestion",
        "description": "Synthetic throughput drop",
    }
    evidence = [{
        "id": "E1",
        "source_ref": "mock:quota",
        "component": "provider-api",
        "event_time": "2026-12-22T15:03:00Z",
        "captured_at": "2026-12-22T15:04:00Z",
        "time_window": {"start": "2026-12-22T15:00:00Z", "end": "2026-12-22T15:30:00Z"},
        "freshness": "fresh",
        "availability": "available",
        "coverage": "complete",
        "redacted_value": {"status_code": 429, "quota_reduced": True},
        "provenance": {"source_type": "external", "tool_name": "mock"},
    }, {
        "id": "E2",
        "source_ref": "mock:throughput",
        "component": "ingestion",
        "event_time": "2026-12-22T15:05:00Z",
        "captured_at": "2026-12-22T15:06:00Z",
        "time_window": {"start": "2026-12-22T15:00:00Z", "end": "2026-12-22T15:30:00Z"},
        "freshness": "fresh",
        "availability": "available",
        "coverage": "complete",
        "redacted_value": {"throughput": 2000, "status": "degraded"},
        "provenance": {"source_type": "synthetic", "tool_name": "mock"},
    }]
    hypotheses = [
        {"id": "H1", "title": "Provider API quota reduction", "mechanism": "quota reduction caused HTTP 429", "component": "provider-api", "requires_corroboration": ["E1"]},
        {"id": "H2", "title": "Database failure", "mechanism": "database failure", "component": "database"},
    ]
    graph = {
        "nodes": ["provider-api", "ingestion"],
        "edges": [{"source": "provider-api", "target": "ingestion", "status": "confirmed", "source_evidence_ids": ["E1"]}],
    }
    report = run_proof_engine(
        incident,
        evidence,
        hypotheses,
        graph,
        llm_client=None,
        verification_options={"run_counterfactual": True, "counterfactual_artifacts": {"requests_per_min": 10000, "quota_per_min": 2000}},
    )
    assert report.incident_id == "I-MOCK"
    assert report.root_cause is not None
    assert report.verification.method == "deterministic_offline_verification"
    assert report.counterfactual.status == "PERFORMED"
